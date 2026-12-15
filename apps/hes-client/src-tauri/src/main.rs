#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use hes_client::{is_allowed_navigation, is_local_bootstrap, validate_server_url};
use std::sync::{Arc, Mutex};
use tauri::{plugin::Builder as PluginBuilder, State, WebviewWindow};
use url::Url;

#[derive(Clone)]
struct AllowedServerOrigin(Arc<Mutex<Option<String>>>);

#[tauri::command]
fn connect_to_server(
    window: WebviewWindow,
    allowed_origin: State<'_, AllowedServerOrigin>,
    server_url: String,
) -> Result<(), String> {
    let current = window
        .url()
        .map_err(|_| "Could not verify the app origin.".to_string())?;
    if !is_local_bootstrap(&current) {
        return Err(
            "Native connection setup is available only on the local app screen.".to_string(),
        );
    }

    let target = validate_server_url(&server_url)?;
    let origin = target.origin().ascii_serialization();
    *allowed_origin
        .0
        .lock()
        .map_err(|_| "The navigation policy is unavailable.".to_string())? = Some(origin);

    if window.navigate(target).is_err() {
        if let Ok(mut origin) = allowed_origin.0.lock() {
            *origin = None;
        }
        return Err("The HES server page could not be opened.".to_string());
    }
    Ok(())
}

fn main() {
    let allowed_origin = Arc::new(Mutex::new(None));
    let navigation_policy = Arc::clone(&allowed_origin);

    tauri::Builder::default()
        .manage(AllowedServerOrigin(allowed_origin))
        .plugin(
            PluginBuilder::<tauri::Wry, ()>::new("navigation-guard")
                .on_navigation(move |_window, url: &Url| {
                    let expected = navigation_policy
                        .lock()
                        .ok()
                        .and_then(|origin| origin.clone());
                    is_allowed_navigation(url, expected.as_deref())
                })
                .build(),
        )
        .invoke_handler(tauri::generate_handler![connect_to_server])
        .run(tauri::generate_context!())
        .expect("error while running HES Trade Agent");
}
