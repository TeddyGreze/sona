//! Sona en application de bureau : une fenêtre native au-dessus du serveur Python existant.

mod backend;
mod commands;
mod security;

use std::sync::Arc;
use std::time::Duration;

use tauri::webview::PageLoadEvent;
use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

use backend::Backend;
use commands::Shell;

fn fatal(app: &AppHandle, message: &str) {
    app.dialog()
        .message(message)
        .title("Sona")
        .kind(MessageDialogKind::Error)
        .blocking_show();
    app.exit(1);
}

fn open_window(app: &AppHandle, backend: &Backend) -> Result<(), String> {
    let port = backend.port;
    let url = tauri::Url::parse(&backend.url()).map_err(|e| e.to_string())?;
    WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
        .title("Sona")
        .inner_size(1180.0, 920.0)
        .min_inner_size(720.0, 560.0)
        .visible(false) // montrée une fois la page chargée : pas d'écran blanc
        .disable_drag_drop_handler() // laisse la page recevoir les liens glissés-déposés
        .on_navigation(move |url| security::is_app_url(url, port))
        .on_page_load(|window, payload| {
            if payload.event() == PageLoadEvent::Finished {
                let _ = window.show();
                let _ = window.set_focus();
            }
        })
        .build()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

pub fn run() {
    let app = tauri::Builder::default()
        // Un second lancement réactive la fenêtre existante au lieu d'ouvrir une deuxième instance.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            commands::save_file,
            commands::pick_folder,
            commands::save_to_folder,
            commands::read_clipboard,
            commands::open_external,
        ])
        .setup(|app| {
            // macOS : menus standard (Sona › Quitter ⌘Q, Édition › Copier, Coller, Annuler…). Ailleurs, aucun menu.
            #[cfg(target_os = "macos")]
            app.set_menu(tauri::menu::Menu::default(app.handle())?)?;

            let handle = app.handle().clone();
            let backend = match Backend::start(app.path().resource_dir().ok()) {
                Ok(b) => Arc::new(b),
                Err(e) => {
                    fatal(&handle, &e);
                    return Ok(());
                }
            };
            app.manage(Shell { backend: backend.clone(), folders: Default::default() });
            std::thread::spawn(move || {
                if let Err(e) = backend.wait_ready(Duration::from_secs(60)).and_then(|_| open_window(&handle, &backend)) {
                    fatal(&handle, &e);
                    return;
                }
                let crash_handle = handle.clone();
                backend.watch(move |message| fatal(&crash_handle, &message));
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("impossible de démarrer Sona");

    app.run(|handle, event| {
        // Fermeture de la fenêtre ou ⌘Q : arrêt propre du serveur et de ses ffmpeg avant de quitter.
        if let RunEvent::Exit = event {
            if let Some(shell) = handle.try_state::<Shell>() {
                shell.backend.shutdown();
            }
        }
    });
}
