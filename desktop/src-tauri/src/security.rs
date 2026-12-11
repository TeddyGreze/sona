//! Règles de sécurité de l'enveloppe, sans dépendance à Tauri : testables seules.

use std::net::TcpListener;
use tauri::Url;

/// Jeton secret du lancement : 32 octets aléatoires, en hexadécimal. Transmis au backend par l'environnement,
/// jamais à la page.
pub fn new_token() -> String {
    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes).expect("générateur aléatoire du système indisponible");
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Port libre sur la boucle locale (choisi par le système), pour ne jamais gêner une autre instance de dev.
pub fn free_port() -> Result<u16, String> {
    let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|e| format!("Aucun port local libre : {e}"))?;
    listener.local_addr().map(|a| a.port()).map_err(|e| e.to_string())
}

/// Port imposé par `SONA_DESKTOP_PORT` (tests de fumée, pare-feu…) : un port non privilégié, toujours sur 127.0.0.1.
pub fn port_override(value: Option<String>) -> Option<u16> {
    value?.trim().parse::<u16>().ok().filter(|p| *p >= 1024)
}

/// La fenêtre ne peut afficher que l'application elle-même.
pub fn is_app_url(url: &Url, port: u16) -> bool {
    url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && url.port() == Some(port)
}

/// Lien à ouvrir dans le navigateur du système : http(s) uniquement, jamais une adresse locale.
pub fn external_http(value: &str) -> Option<Url> {
    let url = Url::parse(value).ok()?;
    if !matches!(url.scheme(), "http" | "https") {
        return None;
    }
    let host = url.host_str()?.trim_start_matches('[').trim_end_matches(']').to_ascii_lowercase();
    let local = host == "localhost" || host.ends_with(".localhost") || host.parse::<std::net::IpAddr>().is_ok_and(|ip| {
        ip.is_loopback() || ip.is_unspecified() || matches!(ip, std::net::IpAddr::V4(v4) if v4.is_private() || v4.is_link_local())
    });
    (!local).then_some(url)
}

/// Identifiant de tâche du backend (uuid4 en hexadécimal).
pub fn is_job_id(value: &str) -> bool {
    value.len() == 32 && value.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

/// Nom proposé dans la boîte « Enregistrer » : un simple nom de fichier, sans chemin ni caractère de contrôle.
pub fn suggested_file_name(value: &str) -> String {
    let last = value.rsplit(['/', '\\']).next().unwrap_or("");
    let clean: String = last.chars().filter(|c| !c.is_control()).collect::<String>().trim().to_string();
    if clean.is_empty() || clean == "." || clean == ".." {
        "Sona".to_string()
    } else {
        clean
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_is_long_and_unique() {
        let (a, b) = (new_token(), new_token());
        assert_eq!(a.len(), 64);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, b);
    }

    #[test]
    fn free_port_is_usable() {
        let port = free_port().unwrap();
        assert!(port > 0);
        assert!(TcpListener::bind(("127.0.0.1", port)).is_ok());
    }

    #[test]
    fn port_override_is_strict() {
        assert_eq!(port_override(Some("47913".into())), Some(47913));
        assert_eq!(port_override(Some(" 8765 ".into())), Some(8765));
        for bad in ["80", "0", "70000", "abc", ""] {
            assert_eq!(port_override(Some(bad.into())), None, "{bad}");
        }
        assert_eq!(port_override(None), None);
    }

    #[test]
    fn window_stays_on_the_app() {
        let ok = |s: &str| is_app_url(&Url::parse(s).unwrap(), 51234);
        assert!(ok("http://127.0.0.1:51234/"));
        assert!(ok("http://127.0.0.1:51234/api/exports/x/file"));
        assert!(!ok("http://127.0.0.1:8765/"));
        assert!(!ok("http://localhost:51234/"));
        assert!(!ok("https://127.0.0.1:51234/"));
        assert!(!ok("https://www.youtube.com/"));
        assert!(!ok("file:///C:/Windows/win.ini"));
    }

    #[test]
    fn only_public_web_links_open_outside() {
        assert!(external_http("https://www.youtube.com/watch?v=x").is_some());
        assert!(external_http("http://example.com").is_some());
        for bad in [
            "javascript:alert(1)", "file:///etc/passwd", "ms-settings:", "http://127.0.0.1:8765/", "http://localhost/",
            "http://[::1]/", "http://192.168.1.1/", "http://10.0.0.2/", "http://0.0.0.0/", "http://app.localhost/", "pas une url",
        ] {
            assert!(external_http(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn job_ids_are_strict() {
        assert!(is_job_id("0123456789abcdef0123456789abcdef"));
        assert!(!is_job_id("0123456789ABCDEF0123456789abcdef"));
        assert!(!is_job_id("../../etc"));
        assert!(!is_job_id(""));
    }

    #[test]
    fn suggested_names_cannot_carry_a_path() {
        assert_eq!(suggested_file_name("One More Time.mp3"), "One More Time.mp3");
        assert_eq!(suggested_file_name("..\\..\\Windows\\x.mp3"), "x.mp3");
        assert_eq!(suggested_file_name("/etc/passwd"), "passwd");
        assert_eq!(suggested_file_name("a\u{0}b\n.mp3"), "ab.mp3");
        assert_eq!(suggested_file_name(".."), "Sona");
        assert_eq!(suggested_file_name(""), "Sona");
    }
}
