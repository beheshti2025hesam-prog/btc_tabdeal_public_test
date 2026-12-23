const COMMANDS: &[&str] = &[
    "check_for_update",
    "download_update",
    "get_update_status",
    "install_update",
    "get_biometric_state",
    "authenticate_biometric",
];

fn main() {
    tauri_plugin::Builder::new(COMMANDS)
        .android_path("android")
        .build();
}
