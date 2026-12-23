mod update;
use serde::Deserialize;
use std::net::IpAddr;
use std::sync::{Arc, Mutex};
use tauri::{plugin::Builder as PluginBuilder, AppHandle, Manager, State, WebviewWindow};
use url::Url;

// Pin the first free HES deployment to the existing Tailscale device hostname.
// A future host change must be reviewed and shipped as a client update.
const APPROVED_HES_HOST: &str = "hes-app.tail27d155.ts.net";

pub fn validate_server_url(raw: &str) -> Result<Url, String> {
    let parsed =
        Url::parse(raw.trim()).map_err(|_| "Enter a valid HTTPS server address.".to_string())?;

    if parsed.scheme() != "https" {
        return Err("The HES server must use HTTPS.".to_string());
    }
    if !parsed.username().is_empty() || parsed.password().is_some() {
        return Err("Credentials must never be embedded in the server address.".to_string());
    }
    if parsed.query().is_some() || parsed.fragment().is_some() {
        return Err("The server address cannot contain a query or fragment.".to_string());
    }
    if parsed.path() != "/" {
        return Err("Use the HES server origin only; paths are not accepted.".to_string());
    }
    if !matches!(parsed.port_or_known_default(), Some(443 | 8443)) {
        return Err(
            "The HES server must use HTTPS port 443 or the approved Funnel port 8443.".to_string(),
        );
    }

    let host = parsed
        .host_str()
        .ok_or_else(|| "The server address needs a hostname.".to_string())?;
    let host_lower = host.to_ascii_lowercase();
    let normalized_host = host_lower.trim_end_matches('.');
    if host_lower.ends_with('.') || normalized_host != APPROVED_HES_HOST {
        return Err("Only the approved HES server hostname is accepted.".to_string());
    }
    if host.parse::<IpAddr>().is_ok()
        || normalized_host == "localhost"
        || normalized_host.ends_with(".localhost")
        || normalized_host.ends_with(".local")
        || normalized_host.ends_with(".internal")
        || normalized_host.ends_with(".home.arpa")
        || normalized_host.ends_with(".lan")
    {
        return Err("Private, local and IP-address endpoints are not accepted.".to_string());
    }

    Ok(parsed)
}

pub fn is_local_bootstrap(url: &Url) -> bool {
    url.port().is_none()
        && matches!(
            (url.scheme(), url.host_str()),
            ("tauri", Some("localhost")) | ("http", Some("tauri.localhost"))
        )
}

pub fn is_allowed_navigation(url: &Url, expected_origin: Option<&str>) -> bool {
    match expected_origin {
        Some(expected) => {
            url.scheme() == "https"
                && url.username().is_empty()
                && url.password().is_none()
                && url.origin().ascii_serialization() == expected
        }
        None => is_local_bootstrap(url),
    }
}
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(rename_all = "camelCase")]
struct UpdaterConfig {
    release_host: String,
    manifest_public_key_hex: String,
    trusted_signer_sha256: String,
}

struct UpdaterConfigState(UpdaterConfig);

#[cfg(target_os = "android")]
struct AndroidUpdaterHandle(tauri::plugin::PluginHandle<tauri::Wry>);

fn ensure_local_bootstrap(window: &WebviewWindow) -> Result<(), String> {
    let current = window
        .url()
        .map_err(|_| "Could not verify the app origin.".to_string())?;
    if !is_local_bootstrap(&current) {
        return Err("Updater controls are available only on the local HES app screen.".into());
    }
    Ok(())
}

fn start_verified_download(
    app: &AppHandle,
    signed_manifest_json: &str,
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
            env!("CARGO_PKG_VERSION"),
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
        let handle = app.state::<AndroidUpdaterHandle>();
        return handle
            .0
            .run_mobile_plugin("downloadUpdate", payload)
            .map_err(|error| format!("Could not start Android background download: {error}"));
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = (app, signed_manifest_json);
        Err("Background APK updates are supported only on Android.".into())
    }
}

#[tauri::command]
fn download_update(
    window: WebviewWindow,
    app: AppHandle,
    signed_manifest_json: String,
) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    start_verified_download(&app, &signed_manifest_json)
}

#[tauri::command]
fn check_for_update(
    window: WebviewWindow,
    app: AppHandle,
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
        let handle = app.state::<AndroidUpdaterHandle>();
        let current_status: serde_json::Value = handle
            .0
            .run_mobile_plugin("getUpdateStatus", serde_json::json!({}))
            .map_err(|error| format!("Could not read the current HES update status: {error}"))?;
        if matches!(
            current_status.get("state").and_then(serde_json::Value::as_str),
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
            .ok_or_else(|| "The HES release channel returned an invalid manifest envelope.".to_string())?;
        return start_verified_download(&app, signed_manifest_json);
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = app;
        Err("Android update checks are supported only on Android.".into())
    }
}

#[tauri::command]
fn get_update_status(window: WebviewWindow, app: AppHandle) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let handle = app.state::<AndroidUpdaterHandle>();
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
fn install_update(window: WebviewWindow, app: AppHandle) -> Result<serde_json::Value, String> {
    ensure_local_bootstrap(&window)?;
    #[cfg(target_os = "android")]
    {
        let handle = app.state::<AndroidUpdaterHandle>();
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

fn updater_plugin() -> tauri::plugin::TauriPlugin<tauri::Wry, Option<UpdaterConfig>> {
    tauri::plugin::Builder::<tauri::Wry, Option<UpdaterConfig>>::new("hes-updater")
        .setup(|app, api| {
            app.manage(UpdaterConfigState(api.config().clone().unwrap_or_default()));
            #[cfg(target_os = "android")]
            {
                let handle = api.register_android_plugin("app.tauri.hes_updater", "HesUpdaterPlugin")?;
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

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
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
        .plugin(updater_plugin())
        .invoke_handler(tauri::generate_handler![connect_to_server])
        .run(tauri::generate_context!())
        .expect("error while running HES Trade Agent");
}

#[cfg(test)]
mod tests {
    use super::{is_allowed_navigation, is_local_bootstrap, validate_server_url};
    use url::Url;

    #[test]
    fn accepts_https_public_domain_origin() {
        assert_eq!(
            validate_server_url("https://hes-app.tail27d155.ts.net")
                .unwrap()
                .as_str(),
            "https://hes-app.tail27d155.ts.net/"
        );
    }

    #[test]
    fn rejects_unapproved_public_hostname() {
        assert!(validate_server_url("https://attacker.example.com").is_err());
    }

    #[test]
    fn rejects_non_https() {
        assert!(validate_server_url("http://app.example.com").is_err());
    }

    #[test]
    fn rejects_private_and_ip_endpoints() {
        for value in [
            "https://localhost",
            "https://localhost.",
            "https://service.local",
            "https://service.local.",
            "https://router.home.arpa",
            "https://10.0.0.4",
            "https://192.168.1.10",
            "https://100.100.5.17",
        ] {
            assert!(validate_server_url(value).is_err(), "{value}");
        }
    }

    #[test]
    fn rejects_embedded_credentials_and_nonstandard_ports() {
        assert!(validate_server_url("https://user:pass@app.example.com").is_err());
        assert_eq!(
            validate_server_url("https://hes-app.tail27d155.ts.net:8443")
                .unwrap()
                .as_str(),
            "https://hes-app.tail27d155.ts.net:8443/"
        );
        assert!(validate_server_url("https://hes-app.tail27d155.ts.net:9443").is_err());
    }

    #[test]
    fn rejects_paths_queries_and_fragments() {
        assert!(validate_server_url("https://hes-app.tail27d155.ts.net/dashboard").is_err());
        assert!(validate_server_url("https://hes-app.tail27d155.ts.net/?token=abc").is_err());
        assert!(validate_server_url("https://hes-app.tail27d155.ts.net/#fragment").is_err());
    }

    #[test]
    fn navigation_allows_only_the_configured_https_origin() {
        let expected = Some("https://app.example.com");
        assert!(is_allowed_navigation(
            &Url::parse("https://app.example.com/dashboard").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://evil.example.net/").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("http://app.example.com/").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://evil.example.net/").unwrap(),
            None
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://localhost/").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://user:pass@app.example.com/").unwrap(),
            expected
        ));
    }

    #[test]
    fn navigation_pins_the_exact_funnel_port() {
        let expected = Some("https://app.example.com:8443");
        assert!(is_allowed_navigation(
            &Url::parse("https://app.example.com:8443/dashboard").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://app.example.com/dashboard").unwrap(),
            expected
        ));
        assert!(!is_allowed_navigation(
            &Url::parse("https://app.example.com:9443/dashboard").unwrap(),
            expected
        ));
    }

    #[test]
    fn native_setup_is_limited_to_local_bootstrap_origin() {
        assert!(is_local_bootstrap(
            &Url::parse("tauri://localhost/index.html").unwrap()
        ));
        assert!(is_local_bootstrap(
            &Url::parse("http://tauri.localhost/index.html").unwrap()
        ));
        for value in [
            "http://localhost/index.html",
            "https://localhost/index.html",
            "https://tauri.localhost/index.html",
            "http://evil.localhost/index.html",
            "http://tauri.localhost:8080/index.html",
        ] {
            assert!(!is_local_bootstrap(&Url::parse(value).unwrap()), "{value}");
        }
        assert!(!is_local_bootstrap(
            &Url::parse("https://app.example.com").unwrap()
        ));
    }
}
