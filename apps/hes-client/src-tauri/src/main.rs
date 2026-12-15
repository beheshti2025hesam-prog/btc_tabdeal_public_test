#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::IpAddr;
use tauri::WebviewWindow;
use url::Url;

fn validate_server_url(raw: &str) -> Result<Url, String> {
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
    if parsed.port_or_known_default() != Some(443) {
        return Err("The HES server must use standard HTTPS port 443.".to_string());
    }

    let host = parsed
        .host_str()
        .ok_or_else(|| "The server address needs a hostname.".to_string())?;
    let host_lower = host.to_ascii_lowercase();
    if host.parse::<IpAddr>().is_ok()
        || host_lower == "localhost"
        || host_lower.ends_with(".localhost")
        || host_lower.ends_with(".local")
        || host_lower.ends_with(".internal")
    {
        return Err("Private, local and IP-address endpoints are not accepted.".to_string());
    }

    Ok(parsed)
}

fn is_local_bootstrap(url: &Url) -> bool {
    matches!(url.scheme(), "tauri" | "http" | "https")
        && matches!(url.host_str(), Some("localhost" | "tauri.localhost"))
}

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

#[cfg(test)]
mod tests {
    use super::{is_local_bootstrap, validate_server_url};
    use url::Url;

    #[test]
    fn accepts_https_public_domain_origin() {
        assert_eq!(
            validate_server_url("https://app.example.com")
                .unwrap()
                .as_str(),
            "https://app.example.com/"
        );
    }

    #[test]
    fn rejects_non_https() {
        assert!(validate_server_url("http://app.example.com").is_err());
    }

    #[test]
    fn rejects_private_and_ip_endpoints() {
        for value in [
            "https://localhost",
            "https://service.local",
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
        assert!(validate_server_url("https://app.example.com:8443").is_err());
    }

    #[test]
    fn rejects_paths_queries_and_fragments() {
        assert!(validate_server_url("https://app.example.com/dashboard").is_err());
        assert!(validate_server_url("https://app.example.com/?token=abc").is_err());
        assert!(validate_server_url("https://app.example.com/#home").is_err());
    }

    #[test]
    fn native_setup_is_limited_to_local_bootstrap_origin() {
        assert!(is_local_bootstrap(
            &Url::parse("tauri://localhost/index.html").unwrap()
        ));
        assert!(is_local_bootstrap(
            &Url::parse("https://tauri.localhost/index.html").unwrap()
        ));
        assert!(!is_local_bootstrap(
            &Url::parse("https://app.example.com").unwrap()
        ));
    }
}
