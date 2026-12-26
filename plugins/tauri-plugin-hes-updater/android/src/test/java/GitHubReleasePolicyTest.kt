package app.tauri.hes_updater

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GitHubReleasePolicyTest {
    private fun release(tag: String, publishedAt: String, draft: Boolean = false, prerelease: Boolean = false): String {
        return """{
          "tag_name":"$tag",
          "published_at":"$publishedAt",
          "draft":$draft,
          "prerelease":$prerelease,
          "assets":[
            {"name":"${GitHubReleasePolicy.MANIFEST_ASSET}","state":"uploaded","browser_download_url":"https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/$tag/${GitHubReleasePolicy.MANIFEST_ASSET}"},
            {"name":"${GitHubReleasePolicy.APK_ASSET}","state":"uploaded","browser_download_url":"https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/$tag/${GitHubReleasePolicy.APK_ASSET}"}
          ]
        }"""
    }

    @Test
    fun selectsNewestPublishedStableReleaseAndIgnoresDraftAndPrerelease() {
        val json = """[
          ${release("hes-android-v1.0.0", "2026-01-01T00:00:00Z")},
          ${release("hes-android-v9.0.0", "2026-12-01T00:00:00Z", draft = true)},
          ${release("hes-android-v8.0.0", "2026-11-01T00:00:00Z", prerelease = true)},
          ${release("hes-android-v1.2.0", "2026-02-01T00:00:00Z")}
        ]"""
        assertEquals(
            "https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.2.0/${GitHubReleasePolicy.MANIFEST_ASSET}",
            GitHubReleasePolicy.latestManifestAssetUrl(json)
        )
    }

    @Test
    fun rejectsMissingOrDuplicateAssets() {
        val missing = """[{"tag_name":"hes-android-v1.0.0","published_at":"2026-01-01T00:00:00Z","draft":false,"prerelease":false,"assets":[]}]"""
        assertFalse(runCatching { GitHubReleasePolicy.latestManifestAssetUrl(missing) }.isSuccess)

        val duplicate = """[{
          "tag_name":"hes-android-v1.0.0",
          "published_at":"2026-01-01T00:00:00Z",
          "draft":false,
          "prerelease":false,
          "assets":[
            {"name":"hes-android-manifest.json","state":"uploaded","browser_download_url":"https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.0.0/hes-android-manifest.json"},
            {"name":"hes-android-manifest.json","state":"uploaded","browser_download_url":"https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.0.0/hes-android-manifest.json"},
            {"name":"HES-Android-ARM64-Signed-Release.apk","state":"uploaded","browser_download_url":"https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.0.0/HES-Android-ARM64-Signed-Release.apk"}
          ]
        }]"""
        assertFalse(runCatching { GitHubReleasePolicy.latestManifestAssetUrl(duplicate) }.isSuccess)
    }

    @Test
    fun acceptsOnlyExpectedApkAssetPath() {
        assertTrue(
            GitHubReleasePolicy.validateApkAssetUrl(
                "https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.2.3/${GitHubReleasePolicy.APK_ASSET}",
                "1.2.3"
            )
        )
        assertFalse(
            GitHubReleasePolicy.validateApkAssetUrl(
                "https://github.com/attacker/repo/releases/download/hes-android-v1.2.3/${GitHubReleasePolicy.APK_ASSET}",
                "1.2.3"
            )
        )
        assertFalse(
            GitHubReleasePolicy.validateApkAssetUrl(
                "https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.2.3/malware.apk",
                "1.2.3"
            )
        )
        assertFalse(
            GitHubReleasePolicy.validateApkAssetUrl(
                "https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v1.2.3/${GitHubReleasePolicy.APK_ASSET}?token=untrusted",
                "1.2.3"
            )
        )
    }

    @Test
    fun redirectAllowlistIsExactHttpsOnlyAndAllowsOpaqueCdnQuery() {
        assertTrue(
            GitHubReleasePolicy.validateRedirectTarget(
                "https://release-assets.githubusercontent.com/path/object?token=temporary"
            )
        )
        assertFalse(
            GitHubReleasePolicy.validateRedirectTarget("http://release-assets.githubusercontent.com/path")
        )
        assertFalse(
            GitHubReleasePolicy.validateRedirectTarget("https://evil.githubusercontent.com/path")
        )
        assertFalse(
            GitHubReleasePolicy.validateRedirectTarget("https://release-assets.githubusercontent.com.evil.test/path")
        )
        assertFalse(
            GitHubReleasePolicy.validateRedirectTarget("https://user@release-assets.githubusercontent.com/path")
        )
    }
}
