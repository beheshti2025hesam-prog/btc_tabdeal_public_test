use semver::Version;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::fmt;
use url::Url;

/// Signed release metadata consumed by the Android update pipeline.
/// Authenticating the manifest itself remains a separate mandatory release-channel step.
#[derive(Debug, Clone, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct UpdateManifest {
    pub version: String,
    pub version_code: u64,
    pub package_id: String,
    pub abi: String,
    pub download_url: String,
    pub sha256: String,
    pub release_notes: String,
    pub published_at: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum UpdateError {
    InvalidVersion,
    NotNewer,
    InvalidVersionCode,
    PackageMismatch,
    AbiMismatch,
    InvalidDownloadUrl,
    UntrustedDownloadHost,
    InvalidDigest,
    DigestMismatch,
}

impl fmt::Display for UpdateError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for UpdateError {}

impl UpdateManifest {
    /// The allowed release host must come from reviewed app configuration,
    /// never from the manifest being validated.
    pub fn validate(
        &self,
        installed_version: &str,
        installed_version_code: u64,
        expected_package_id: &str,
        expected_abi: &str,
        allowed_release_host: &str,
    ) -> Result<(), UpdateError> {
        let candidate =
            Version::parse(&self.version).map_err(|_| UpdateError::InvalidVersion)?;
        let installed =
            Version::parse(installed_version).map_err(|_| UpdateError::InvalidVersion)?;

        if candidate <= installed {
            return Err(UpdateError::NotNewer);
        }
        if self.version_code <= installed_version_code || self.version_code == 0 {
            return Err(UpdateError::InvalidVersionCode);
        }
        if self.package_id != expected_package_id {
            return Err(UpdateError::PackageMismatch);
        }
        if self.abi != expected_abi {
            return Err(UpdateError::AbiMismatch);
        }

        let url = Url::parse(&self.download_url).map_err(|_| UpdateError::InvalidDownloadUrl)?;
        if url.scheme() != "https"
            || !url.username().is_empty()
            || url.password().is_some()
            || url.host_str() != Some(allowed_release_host)
            || url.port_or_known_default() != Some(443)
            || url.query().is_some()
            || url.fragment().is_some()
            || url.path().is_empty()
            || url.path() == "/"
        {
            return Err(UpdateError::UntrustedDownloadHost);
        }

        if self.sha256.len() != 64
            || !self.sha256.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(UpdateError::InvalidDigest);
        }
        Ok(())
    }

    /// Verify downloaded bytes before any installer handoff.
    pub fn verify_bytes(&self, artifact: &[u8]) -> Result<(), UpdateError> {
        if self.sha256.len() != 64
            || !self.sha256.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(UpdateError::InvalidDigest);
        }
        let actual = format!("{:x}", Sha256::digest(artifact));
        if !actual.eq_ignore_ascii_case(&self.sha256) {
            return Err(UpdateError::DigestMismatch);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::{UpdateError, UpdateManifest};

    fn manifest() -> UpdateManifest {
        UpdateManifest {
            version: "0.2.0".into(),
            version_code: 2,
            package_id: "com.hes.tradeagent".into(),
            abi: "arm64-v8a".into(),
            download_url: "https://releases.example.org/android/hes-0.2.0.apk".into(),
            sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".into(),
            release_notes: "Security and reliability improvements".into(),
            published_at: 1_798_000_000,
        }
    }

    #[test]
    fn accepts_only_a_newer_matching_arm64_release() {
        assert!(manifest()
            .validate(
                "0.1.0",
                1,
                "com.hes.tradeagent",
                "arm64-v8a",
                "releases.example.org"
            )
            .is_ok());
    }

    #[test]
    fn rejects_downgrades_and_equal_versions() {
        let mut m = manifest();
        m.version = "0.1.0".into();
        assert_eq!(
            m.validate(
                "0.1.0",
                1,
                "com.hes.tradeagent",
                "arm64-v8a",
                "releases.example.org"
            ),
            Err(UpdateError::NotNewer)
        );
    }

    #[test]
    fn rejects_non_monotonic_version_code() {
        let mut m = manifest();
        m.version_code = 1;
        assert_eq!(
            m.validate(
                "0.1.0",
                1,
                "com.hes.tradeagent",
                "arm64-v8a",
                "releases.example.org"
            ),
            Err(UpdateError::InvalidVersionCode)
        );
    }

    #[test]
    fn rejects_wrong_package_or_abi() {
        let mut m = manifest();
        m.package_id = "com.attacker.app".into();
        assert_eq!(
            m.validate(
                "0.1.0",
                1,
                "com.hes.tradeagent",
                "arm64-v8a",
                "releases.example.org"
            ),
            Err(UpdateError::PackageMismatch)
        );

        let mut m = manifest();
        m.abi = "x86_64".into();
        assert_eq!(
            m.validate(
                "0.1.0",
                1,
                "com.hes.tradeagent",
                "arm64-v8a",
                "releases.example.org"
            ),
            Err(UpdateError::AbiMismatch)
        );
    }

    #[test]
    fn rejects_untrusted_or_non_https_download_urls() {
        for url in [
            "http://releases.example.org/android/app.apk",
            "https://evil.example.org/android/app.apk",
            "https://user:pass@releases.example.org/android/app.apk",
            "https://releases.example.org:8443/android/app.apk",
            "https://releases.example.org/android/app.apk?token=secret",
            "https://releases.example.org/",
        ] {
            let mut m = manifest();
            m.download_url = url.into();
            assert_eq!(
                m.validate(
                    "0.1.0",
                    1,
                    "com.hes.tradeagent",
                    "arm64-v8a",
                    "releases.example.org"
                ),
                Err(UpdateError::UntrustedDownloadHost),
                "accepted {url}"
            );
        }
    }

    #[test]
    fn verifies_sha256_of_downloaded_artifact() {
        let m = manifest();
        assert!(m.verify_bytes(b"abc").is_ok());
        assert_eq!(m.verify_bytes(b"abd"), Err(UpdateError::DigestMismatch));
    }

    #[test]
    fn rejects_malformed_digest() {
        let mut m = manifest();
        m.sha256 = "not-a-digest".into();
        assert_eq!(m.verify_bytes(b"abc"), Err(UpdateError::InvalidDigest));
    }
}
