//! Le serveur Python de Sona, lancé et surveillé par l'enveloppe.
//!
//! L'enveloppe joue le rôle du superviseur de `uv run sona` : elle choisit le port, transmet son PID (le backend
//! s'arrête s'il disparaît), relance le backend quand il sort avec le code 75 (redémarrage demandé après une
//! mise à jour de yt-dlp) et l'arrête proprement à la fermeture. Sous Windows, le backend vit dans un Job Object
//! « tuer à la fermeture » : même si l'application est tuée brutalement, aucun ffmpeg ne reste orphelin.

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use serde_json::Value;

use crate::security;

pub const RESTART_CODE: i32 = 75;

/// Comment lancer le backend : exécutable figé embarqué (application installée) ou `uv` (développement).
struct Launch {
    program: PathBuf,
    args: Vec<String>,
    cwd: PathBuf,
    bin_dir: Option<PathBuf>,
}

impl Launch {
    fn resolve(resource_dir: Option<PathBuf>) -> Result<Self, String> {
        if let Some(res) = resource_dir {
            let exe = res.join("backend").join(if cfg!(windows) { "sona-backend.exe" } else { "sona-backend" });
            if exe.is_file() {
                return Ok(Launch { program: exe, args: vec![], cwd: res.clone(), bin_dir: Some(res.join("bin")) });
            }
        }
        if cfg!(debug_assertions) {
            // Développement : le dépôt est deux niveaux au-dessus de desktop/src-tauri.
            let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
            let repo = repo.canonicalize().unwrap_or(repo);
            let args = ["run", "--no-sync", "--project"].iter().map(|s| s.to_string())
                .chain([repo.to_string_lossy().into_owned()])
                .chain(["python", "-m", "sona.main"].iter().map(|s| s.to_string()))
                .collect();
            return Ok(Launch { program: PathBuf::from("uv"), args, cwd: repo, bin_dir: None });
        }
        Err("Installation incomplète : le serveur de Sona est introuvable. Réinstallez l'application.".into())
    }
}

pub struct Backend {
    pub port: u16,
    pub token: String,
    launch: Launch,
    child: Mutex<Option<Child>>,
    stopping: AtomicBool,
    #[cfg(windows)]
    job: win32job::Job,
}

impl Backend {
    pub fn start(resource_dir: Option<PathBuf>) -> Result<Self, String> {
        let backend = Backend {
            port: match security::port_override(std::env::var("SONA_DESKTOP_PORT").ok()) {
                Some(port) => port,
                None => security::free_port()?,
            },
            token: security::new_token(),
            launch: Launch::resolve(resource_dir)?,
            child: Mutex::new(None),
            stopping: AtomicBool::new(false),
            #[cfg(windows)]
            job: kill_on_close_job()?,
        };
        backend.spawn()?;
        Ok(backend)
    }

    pub fn url(&self) -> String {
        format!("http://127.0.0.1:{}/", self.port)
    }

    fn spawn(&self) -> Result<(), String> {
        let l = &self.launch;
        let mut cmd = Command::new(&l.program);
        cmd.args(&l.args)
            .current_dir(&l.cwd)
            .env("SONA_CHILD", "1")
            .env("SONA_PORT", self.port.to_string())
            .env("SONA_DESKTOP_TOKEN", &self.token)
            .env("SONA_SUPERVISOR_PID", std::process::id().to_string())
            .env("SONA_OPEN_BROWSER", "0")
            .env("PYTHONIOENCODING", "utf-8")
            .stdin(Stdio::null());
        if let Some(bin) = &l.bin_dir {
            cmd.env("SONA_BUNDLED_BIN", bin);
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            cmd.process_group(0); // arrêt de tout le groupe (backend + ffmpeg) d'un seul signal
        }
        let child = cmd.spawn().map_err(|e| format!("Impossible de lancer le serveur de Sona : {e}"))?;
        #[cfg(windows)]
        {
            use std::os::windows::io::AsRawHandle;
            self.job
                .assign_process(child.as_raw_handle() as isize)
                .map_err(|e| format!("Impossible de rattacher le serveur à l'application : {e}"))?;
        }
        *self.child.lock().unwrap() = Some(child);
        Ok(())
    }

    /// Attend que le backend réponde ; échoue tout de suite s'il s'arrête en route.
    pub fn wait_ready(&self, timeout: Duration) -> Result<(), String> {
        let deadline = Instant::now() + timeout;
        loop {
            if self.get("/api/health").is_ok() {
                return Ok(());
            }
            if let Some(code) = self.exited() {
                return Err(format!("Le serveur de Sona s'est arrêté au démarrage (code {code})."));
            }
            if Instant::now() >= deadline {
                return Err("Le serveur de Sona ne répond pas.".into());
            }
            thread::sleep(Duration::from_millis(100));
        }
    }

    fn exited(&self) -> Option<i32> {
        let mut guard = self.child.lock().unwrap();
        let child = guard.as_mut()?;
        match child.try_wait() {
            Ok(Some(status)) => Some(status.code().unwrap_or(-1)),
            _ => None,
        }
    }

    /// Surveille le backend : relance sur le code 75, appelle `on_crash` sur un arrêt inattendu.
    pub fn watch(self: std::sync::Arc<Self>, on_crash: impl Fn(String) + Send + 'static) {
        thread::spawn(move || loop {
            thread::sleep(Duration::from_millis(250));
            if self.stopping.load(Ordering::SeqCst) {
                return;
            }
            let Some(code) = self.exited() else { continue };
            if self.stopping.load(Ordering::SeqCst) {
                return;
            }
            if code == RESTART_CODE {
                wait_port_free(self.port, Duration::from_secs(15));
                if let Err(e) = self.spawn().and_then(|_| self.wait_ready(Duration::from_secs(60))) {
                    on_crash(e);
                    return;
                }
                continue;
            }
            on_crash(format!("Le serveur de Sona s'est arrêté de façon inattendue (code {code})."));
            return;
        });
    }

    /// Fermeture de l'application : arrêt propre demandé au backend, puis arrêt forcé passé 4 s.
    pub fn shutdown(&self) {
        self.stopping.store(true, Ordering::SeqCst);
        let _ = self.post("/api/desktop/shutdown", serde_json::json!({}), Duration::from_secs(1));
        let deadline = Instant::now() + Duration::from_secs(4);
        while Instant::now() < deadline {
            if self.exited().is_some() {
                break;
            }
            thread::sleep(Duration::from_millis(50));
        }
        if let Some(mut child) = self.child.lock().unwrap().take() {
            if child.try_wait().ok().flatten().is_none() {
                #[cfg(unix)]
                unsafe {
                    libc::killpg(child.id() as i32, libc::SIGKILL);
                }
                let _ = child.kill();
                let _ = child.wait();
            }
        }
        // Windows : le Job Object, fermé avec l'application, termine tout processus restant.
    }

    fn get(&self, path: &str) -> Result<Value, String> {
        let res = ureq::get(&format!("http://127.0.0.1:{}{path}", self.port))
            .timeout(Duration::from_millis(800))
            .call()
            .map_err(|e| e.to_string())?;
        res.into_json().map_err(|e| e.to_string())
    }

    /// Requête vers le backend avec le jeton du lancement ; renvoie le message d'erreur du serveur s'il y en a un.
    pub fn post(&self, path: &str, body: Value, timeout: Duration) -> Result<Value, String> {
        let req = ureq::post(&format!("http://127.0.0.1:{}{path}", self.port))
            .set("x-sona-token", &self.token)
            .timeout(timeout);
        match req.send_json(body) {
            Ok(res) => res.into_json().map_err(|e| e.to_string()),
            Err(ureq::Error::Status(_, res)) => {
                let detail = res.into_json::<Value>().ok().and_then(|v| v["detail"].as_str().map(String::from));
                Err(detail.unwrap_or_else(|| "Le serveur de Sona a refusé l'opération.".into()))
            }
            Err(_) => Err("Le serveur de Sona ne répond pas.".into()),
        }
    }
}

fn wait_port_free(port: u16, timeout: Duration) {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline && std::net::TcpListener::bind(("127.0.0.1", port)).is_err() {
        thread::sleep(Duration::from_millis(100));
    }
}

#[cfg(windows)]
fn kill_on_close_job() -> Result<win32job::Job, String> {
    let job = win32job::Job::create().map_err(|e| e.to_string())?;
    let mut info = job.query_extended_limit_info().map_err(|e| e.to_string())?;
    info.limit_kill_on_job_close();
    job.set_extended_limit_info(&mut info).map_err(|e| e.to_string())?;
    Ok(job)
}
