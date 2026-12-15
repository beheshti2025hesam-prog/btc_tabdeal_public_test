#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use hes_client::{is_local_bootstrap, validate_server_url};
use tauri::WebviewWindow;
use url::Url;

#[tauri::command]
fn connect_to_server(window: WebviewWindow, server_url: String) -> Result<(), String> {
    let current = window
        .url()
        .map_err(|_| "Could not verify the app origin.".to_string())?;
    if !is_local_bootstrap(&current) {
        return Err(
            "Native connection setup is available only on the local app screen.".to_string(),
        );
    }

    let target = validate_server_url(&server_url)?;
    window
        .navigate(target)
        .map_err(|_| "The HES server page could not be opened.".to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![connect_to_server])
        .run(tauri::generate_context!())
        .expect("error while running HES Trade Agent");
}
