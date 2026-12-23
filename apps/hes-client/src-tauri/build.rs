const COMMANDS: &[&str] = &["check_for_update", "download_update", "get_update_status", "install_update"];

fn main() {
    tauri_plugin::Builder::new(COMMANDS)
        .android_path("android")
        .build();
    tauri_build::build()
}
