//! Les seules commandes que la page peut appeler. Les chemins choisis dans les boîtes de dialogue partent
//! directement au backend avec le jeton du lancement : la page ne reçoit qu'un nom de fichier ou de dossier.

use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::Serialize;
use serde_json::json;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_clipboard_manager::ClipboardExt;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

use crate::backend::Backend;
use crate::security;

const SAVE_KINDS: [&str; 5] = ["export", "exportLrc", "batchFile", "batchLrc", "zip"];
const WRITE_TIMEOUT: Duration = Duration::from_secs(600);

pub struct Shell {
    pub backend: Arc<Backend>,
    /// Dossiers choisis, connus de la page seulement par un identifiant opaque.
    pub folders: Mutex<HashMap<String, PathBuf>>,
}

#[derive(Serialize)]
pub struct FolderHandle {
    id: String,
    name: String,
}

fn dialog_filter(name: &str) -> Option<(String, String)> {
    let ext = name.rsplit_once('.')?.1.to_ascii_lowercase();
    let label = match ext.as_str() {
        "lrc" => "Paroles synchronisées".to_string(),
        "zip" => "Archive ZIP".to_string(),
        other => format!("Audio {}", other.to_uppercase()),
    };
    Some((label, ext))
}

/// Tests automatisés, versions de développement uniquement (retiré de la version publiée à la compilation) :
/// les boîtes de dialogue répondent seules par ce dossier, sans s'afficher.
#[cfg(debug_assertions)]
fn test_dialog_dir() -> Option<PathBuf> {
    std::env::var_os("SONA_TEST_DIALOG_DIR").map(PathBuf::from)
}
#[cfg(not(debug_assertions))]
fn test_dialog_dir() -> Option<PathBuf> {
    None
}

async fn blocking<T: Send + 'static>(f: impl FnOnce() -> Result<T, String> + Send + 'static) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(f).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn save_file(
    app: AppHandle,
    shell: State<'_, Shell>,
    kind: String,
    id: String,
    index: Option<u32>,
    suggested_name: String,
) -> Result<Option<String>, String> {
    if !SAVE_KINDS.contains(&kind.as_str()) || !security::is_job_id(&id) {
        return Err("Demande d'enregistrement invalide.".into());
    }
    let name = security::suggested_file_name(&suggested_name);
    let backend = shell.backend.clone();
    blocking(move || {
        if let Some(dir) = test_dialog_dir() {
            let res = backend.post("/api/desktop/save", json!({"kind": kind, "id": id, "index": index, "path": dir.join(&name)}), WRITE_TIMEOUT)?;
            return Ok(res["name"].as_str().map(String::from));
        }
        let mut dialog = app.dialog().file().set_file_name(&name);
        if let Some((label, ext)) = dialog_filter(&name) {
            dialog = dialog.add_filter(label, &[ext.as_str()]);
        }
        if let Some(window) = app.get_webview_window("main") {
            dialog = dialog.set_parent(&window);
        }
        let Some(path) = dialog.blocking_save_file() else { return Ok(None) };
        let path = path.into_path().map_err(|_| "Emplacement non pris en charge.".to_string())?;
        let res = backend.post("/api/desktop/save", json!({"kind": kind, "id": id, "index": index, "path": path}), WRITE_TIMEOUT)?;
        Ok(res["name"].as_str().map(String::from))
    })
    .await
}

#[tauri::command]
pub async fn pick_folder(app: AppHandle, shell: State<'_, Shell>) -> Result<Option<FolderHandle>, String> {
    let picked = blocking(move || {
        if let Some(dir) = test_dialog_dir() {
            return Ok(Some(dir));
        }
        let mut dialog = app.dialog().file();
        if let Some(window) = app.get_webview_window("main") {
            dialog = dialog.set_parent(&window);
        }
        Ok(dialog.blocking_pick_folder().and_then(|p| p.into_path().ok()))
    })
    .await?;
    let Some(path) = picked else { return Ok(None) };
    let id = security::new_token()[..16].to_string();
    let name = path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_else(|| path.to_string_lossy().into_owned());
    shell.folders.lock().unwrap().insert(id.clone(), path);
    Ok(Some(FolderHandle { id, name }))
}

#[tauri::command]
pub async fn save_to_folder(shell: State<'_, Shell>, folder_id: String, batch_id: String, index: u32) -> Result<Vec<String>, String> {
    if !security::is_job_id(&batch_id) {
        return Err("Demande d'enregistrement invalide.".into());
    }
    let dir = shell.folders.lock().unwrap().get(&folder_id).cloned().ok_or("Choisissez à nouveau le dossier.")?;
    let backend = shell.backend.clone();
    blocking(move || {
        let res = backend.post("/api/desktop/save-folder", json!({"batchId": batch_id, "dir": dir, "index": index}), WRITE_TIMEOUT)?;
        Ok(res["saved"].as_array().map(|a| a.iter().filter_map(|v| v.as_str().map(String::from)).collect()).unwrap_or_default())
    })
    .await
}

#[tauri::command]
pub fn read_clipboard(app: AppHandle) -> Result<String, String> {
    app.clipboard().read_text().or_else(|_| Ok(String::new()))
}

#[tauri::command]
pub fn open_external(app: AppHandle, url: String) -> Result<(), String> {
    let url = security::external_http(&url).ok_or("Ce lien ne peut pas être ouvert.")?;
    app.opener().open_url(url.as_str(), None::<&str>).map_err(|e| e.to_string())
}
