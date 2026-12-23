use ed25519_dalek::{Signature, VerifyingKey};
use semver::Version;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fmt;
use url::Url;

/// Release metadata. The signed wrapper authenticates this exact struct serialization.
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq, Eq)]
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

/// Signature is lowercase or uppercase hex over serde_json serialization of manifest.
/// The verifying key must be pinned in reviewed application configuration.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SignedUpdateManifest {
    manifest: UpdateManifest,
    signature_hex: String,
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
    InvalidSignatureEncoding,
    InvalidPublicKey,
    InvalidSignature,
    ManifestEncoding,
}

impl fmt::Display for UpdateError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for UpdateError {}

pub fn decode_public_key_hex(value: &str) -> Result<[u8; 32], UpdateError> {
    decode_hex::<32>(value)
}

pub fn verify_signed_manifest_json(
    json: &str,
    trusted_public_key: &[u8; 32],
) -> Result<UpdateManifest, UpdateError> {
    let signed: SignedUpdateManifest =
        serde_json::from_str(json).map_err(|_| UpdateError::ManifestEncoding)?;
    signed.verify(trusted_public_key)
}

impl SignedUpdateManifest {
    /// Authenticate metadata before trusting its URL, version, or digest.
    /// The caller must supply a public key pinned outside the downloaded manifest.
    pub fn verify(self, trusted_public_key: &[u8; 32]) -> Result<UpdateManifest, UpdateError> {
        let key = VerifyingKey::from_bytes(trusted_public_key)
            .map_err(|_| UpdateError::InvalidPublicKey)?;
        let signature_bytes = decode_hex::<64>(&self.signature_hex)?;
        let signature = Signature::from_bytes(&signature_bytes);
        let payload =
            serde_json::to_vec(&self.manifest).map_err(|_| UpdateError::ManifestEncoding)?;
        key.verify_strict(&payload, &signature)
            .map_err(|_| UpdateError::InvalidSignature)?;
        Ok(self.manifest)
    }
}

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
        let candidate = Version::parse(&self.version).map_err(|_| UpdateError::InvalidVersion)?;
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

        if self.sha256.len() != 64 || !self.sha256.bytes().all(|byte| byte.is_ascii_hexdigit()) {
            return Err(UpdateError::InvalidDigest);
        }
        Ok(())
    }

    /// Verify downloaded bytes before any installer handoff.
    pub fn verify_bytes(&self, artifact: &[u8]) -> Result<(), UpdateError> {
        if self.sha256.len() != 64 || !self.sha256.bytes().all(|byte| byte.is_ascii_hexdigit()) {
            return Err(UpdateError::InvalidDigest);
        }
        let actual = format!("{:x}", Sha256::digest(artifact));
        if !actual.eq_ignore_ascii_case(&self.sha256) {
            return Err(UpdateError::DigestMismatch);
        }
        Ok(())
    }
}

fn decode_hex<const N: usize>(value: &str) -> Result<[u8; N], UpdateError> {
    if value.len() != N * 2 || !value.is_ascii() {
        return Err(UpdateError::InvalidSignatureEncoding);
    }
    let mut output = [0_u8; N];
    for (index, chunk) in value.as_bytes().chunks_exact(2).enumerate() {
        let pair = std::str::from_utf8(chunk).map_err(|_| UpdateError::InvalidSignatureEncoding)?;
        output[index] =
            u8::from_str_radix(pair, 16).map_err(|_| UpdateError::InvalidSignatureEncoding)?;
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::{SignedUpdateManifest, UpdateError, UpdateManifest};
    use ed25519_dalek::{Signer, SigningKey};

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

    fn signed_manifest(signing_key: &SigningKey) -> SignedUpdateManifest {
        let manifest = manifest();
        let payload = serde_json::to_vec(&manifest).unwrap();
        let signature = signing_key.sign(&payload);
        let signature_hex = signature
            .to_bytes()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
        SignedUpdateManifest {
            manifest,
            signature_hex,
        }
    }

    #[test]
    fn verifies_ed25519_signature_before_metadata_is_trusted() {
        let signing_key = SigningKey::from_bytes(&[7_u8; 32]);
        let signed = signed_manifest(&signing_key);
        assert_eq!(
            signed.verify(&signing_key.verifying_key().to_bytes()),
            Ok(manifest())
        );
    }

    #[test]
    fn rejects_tampered_manifest_and_wrong_signing_key() {
        let signing_key = SigningKey::from_bytes(&[7_u8; 32]);
        let other_key = SigningKey::from_bytes(&[8_u8; 32]);
        let signed = signed_manifest(&signing_key);
        assert_eq!(
            signed.clone().verify(&other_key.verifying_key().to_bytes()),
            Err(UpdateError::InvalidSignature)
        );

        let mut tampered = signed;
        tampered.manifest.download_url = "https://evil.example.org/malware.apk".into();
        assert_eq!(
            tampered.verify(&signing_key.verifying_key().to_bytes()),
            Err(UpdateError::InvalidSignature)
        );
    }

    #[test]
    fn rejects_malformed_signature_encoding() {
        let signing_key = SigningKey::from_bytes(&[7_u8; 32]);
        let mut signed = signed_manifest(&signing_key);
        signed.signature_hex = "not-a-signature".into();
        assert_eq!(
            signed.verify(&signing_key.verifying_key().to_bytes()),
            Err(UpdateError::InvalidSignatureEncoding)
        );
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

    #[test]
    fn signed_manifest_json_rejects_unknown_fields() {
        let json = r#"{
            "manifest": {
                "version": "0.2.0",
                "version_code": 2,
                "package_id": "com.hes.tradeagent",
                "abi": "arm64-v8a",
                "download_url": "https://releases.example.org/android/app.apk",
                "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
                "release_notes": "Test",
                "published_at": 1798000000,
                "unexpected": "must-not-be-ignored"
            },
            "signature_hex": "00"
        }"#;
        assert!(serde_json::from_str::<SignedUpdateManifest>(json).is_err());
    }

    #[test]
    fn signed_manifest_json_requires_both_envelope_fields() {
        assert!(serde_json::from_str::<SignedUpdateManifest>(r#"{"manifest":{}}"#).is_err());
        assert!(serde_json::from_str::<SignedUpdateManifest>(r#"{"signature_hex":"00"}"#).is_err());
        assert!(serde_json::from_str::<SignedUpdateManifest>("not-json").is_err());
    }
}
