fn main() {
    // Les commandes de l'application ne sont accessibles qu'aux fenêtres auxquelles une capacité les accorde.
    const COMMANDS: &[&str] = &["save_file", "pick_folder", "save_to_folder", "read_clipboard", "open_external"];
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(COMMANDS)))
        .expect("échec de la préparation de Tauri");
}
