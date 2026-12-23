mod update;

use serde::Deserialize;
use tauri::{plugin::Builder, AppHandle, Manager, Runtime, WebviewWindow};

#[cfg(target_os = "android")]
use tauri::plugin::PluginHandle;

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdaterConfig {
    release_host: String,
    manifest_public_key_hex: String,
    trusted_signer_sha256: String,
}

struct UpdaterConfigState(UpdaterConfig);

#[cfg(target_os = "android")]
struct AndroidUpdaterHandle<R: Runtime>(PluginHandle<R>);

fn ensure_local_bootstrap<R: Runtime>(window: &WebviewWindow<R>) -> Result<(), String> {
    let current = window
        .url()
        .map_err(|_| "Could not verify the app origin.".to_string())?;
    if current.port().is_some()
        || !matches!(
            (current.scheme(), current.host_str()),
            ("tauri", Some("localhost")) | ("http", Some("tauri.localhost"))
        )
    {
        return Err("Updater controls are available only on the local HES app screen.".into());
    }
    Ok(())
}

fn start_verified_download<R: Runtime>(
    app: &AppHandle<R>,
    signed_manifest_json: &str,
    installed_version: &str,
) -> Result<serde_json::Value, String> {
    #[cfg(target_os = "android")]
    {
        let config = app.state::<UpdaterConfigState>().0.clone();
        if config.release_host.trim().is_empty()
            || config.manifest_public_key_hex.trim().is_empty()
            || config.trusted_signer_sha256.trim().is_empty()
        {
            return Err("The signed HES Android update channel is not configured.".into());
        }
        let public_key = update::decode_public_key_hex(&config.manifest_public_key_hex)
            .map_err(|error| format!("Invalid pinned update public key: {error}"))?;
        let manifest = update::verify_signed_manifest_json(signed_manifest_json, &public_key)
            .map_err(|error| format!("Update manifest verification failed: {error}"))?;
        match manifest.validate(
            installed_version,
            0,
            "com.hes.tradeagent",
            "arm64-v8a",
            &config.release_host,
        ) {
            Ok(()) => {}
            Err(update::UpdateError::NotNewer) => {
                return Ok(serde_json::json!({ "state": "up_to_date" }));
            }
            Err(error) => return Err(format!("Update manifest rejected: {error}")),
        }
        let payload = serde_json::json!({
            "downloadUrl": manifest.download_url,
            "sha256": manifest.sha256,
            "version": manifest.version,
            "versionCode": manifest.version_code,
            "packageId": manifest.package_id,
            "abi": manifest.abi,
            "trustedSignerSha256": config.trusted_signer_sha256
        });
        let handle = app.state::<AndroidUpdaterHandle<R>>();
        return handle
            .0
            .run_mobile_plugin("downloadUpdate", payload)
            .map_err(|error| format!("Could not start Android background download: {error}"));
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = (app, signed_manifest_json, installed_version);
        Err("Background APK updates are supported only on Android.".into())
    }
}

#[tauri::command]
fn download_update<R: Runtime>(
    window: WebviewWindow<R>,
    app: AppHandle<R>,
    signed_manifest_json: String,
) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let handle = app.state::<AndroidUpdaterHandle<R>>();
        let current_status: serde_json::Value = handle
            .0
            .run_mobile_plugin("getUpdateStatus", serde_json::json!({}))
            .map_err(|error| format!("Could not read the installed HES version: {error}"))?;
        let installed_version = current_status
            .get("installedVersionName")
            .and_then(serde_json::Value::as_str)
            .ok_or_else(|| "Installed HES version name is unavailable.".to_string())?;
        return start_verified_download(&app, &signed_manifest_json, installed_version);
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = (app, signed_manifest_json);
        Err("Background APK updates are supported only on Android.".into())
    }
}

#[tauri::command]
fn check_for_update<R: Runtime>(
    window: WebviewWindow<R>,
    app: AppHandle<R>,
) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let config = app.state::<UpdaterConfigState>().0.clone();
        if config.release_host.trim().is_empty()
            || config.manifest_public_key_hex.trim().is_empty()
            || config.trusted_signer_sha256.trim().is_empty()
        {
            return Err("The signed HES Android update channel is not configured.".into());
        }
        let handle = app.state::<AndroidUpdaterHandle<R>>();
        let current_status: serde_json::Value = handle
            .0
            .run_mobile_plugin("getUpdateStatus", serde_json::json!({}))
            .map_err(|error| format!("Could not read the current HES update status: {error}"))?;
        if matches!(
            current_status
                .get("state")
                .and_then(serde_json::Value::as_str),
            Some("downloading" | "verified")
        ) {
            return Ok(current_status);
        }
        let response: serde_json::Value = handle
            .0
            .run_mobile_plugin("fetchManifest", serde_json::json!({}))
            .map_err(|error| format!("Could not check the HES release channel: {error}"))?;
        let signed_manifest_json = response
            .get("signedManifestJson")
            .and_then(serde_json::Value::as_str)
            .ok_or_else(|| {
                "The HES release channel returned an invalid manifest envelope.".to_string()
            })?;
        let installed_version = current_status
            .get("installedVersionName")
            .and_then(serde_json::Value::as_str)
            .ok_or_else(|| "Installed HES version name is unavailable.".to_string())?;
        return start_verified_download(&app, signed_manifest_json, installed_version);
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = app;
        Err("Android update checks are supported only on Android.".into())
    }
}

#[tauri::command]
fn get_update_status<R: Runtime>(
    window: WebviewWindow<R>,
    app: AppHandle<R>,
) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let handle = app.state::<AndroidUpdaterHandle<R>>();
        return handle
            .0
            .run_mobile_plugin("getUpdateStatus", serde_json::json!({}))
            .map_err(|error| format!("Could not read update status: {error}"));
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = app;
        Err("Android update status is available only on Android.".into())
    }
}

#[tauri::command]
fn install_update<R: Runtime>(
    window: WebviewWindow<R>,
    app: AppHandle<R>,
) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let handle = app.state::<AndroidUpdaterHandle<R>>();
        return handle
            .0
            .run_mobile_plugin("installUpdate", serde_json::json!({}))
            .map_err(|error| format!("Could not open Android package installer: {error}"));
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = app;
        Err("APK installation is supported only on Android.".into())
    }
}

pub fn init<R: Runtime>() -> tauri::plugin::TauriPlugin<R, Option<UpdaterConfig>> {
    Builder::<R, Option<UpdaterConfig>>::new("hes-updater")
        .setup(|app, api| {
            app.manage(UpdaterConfigState(api.config().clone().unwrap_or_default()));
            #[cfg(target_os = "android")]
            {
                let handle =
                    api.register_android_plugin("app.tauri.hes_updater", "HesUpdaterPlugin")?;
                app.manage(AndroidUpdaterHandle(handle));
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            check_for_update,
            download_update,
            get_update_status,
            install_update
        ])
        .build()
}
