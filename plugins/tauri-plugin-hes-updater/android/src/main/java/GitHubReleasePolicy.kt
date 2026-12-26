package app.tauri.hes_updater

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.util.Locale

internal object GitHubReleasePolicy {
    const val REPOSITORY = "beheshti2025hesam-prog/btc_tabdeal_public_test"
    const val MANIFEST_ASSET = "hes-android-manifest.json"
    const val APK_ASSET = "HES-Android-ARM64-Signed-Release.apk"
    private const val TAG_PREFIX = "hes-android-v"
    private val stableTag = Regex("""^hes-android-v[0-9]+\.[0-9]+\.[0-9]+$""")

    fun latestManifestAssetUrl(releasesJson: String): String {
        val releases = JSONArray(releasesJson)
        val candidates = mutableListOf<Pair<String, String>>()
        for (index in 0 until releases.length()) {
            val release = releases.optJSONObject(index) ?: continue
            if (release.optBoolean("draft", true) || release.optBoolean("prerelease", true)) continue
            val tag = release.optString("tag_name", "")
            if (!stableTag.matches(tag)) continue
            val publishedAt = release.optString("published_at", "")
            if (publishedAt.isBlank()) continue
            val assets = release.optJSONArray("assets") ?: continue
            val manifestAssets = mutableListOf<JSONObject>()
            val apkAssets = mutableListOf<JSONObject>()
            for (assetIndex in 0 until assets.length()) {
                val asset = assets.optJSONObject(assetIndex) ?: continue
                when (asset.optString("name", "")) {
                    MANIFEST_ASSET -> manifestAssets += asset
                    APK_ASSET -> apkAssets += asset
                }
            }
            if (manifestAssets.size != 1 || apkAssets.size != 1) continue
            val manifestAsset = manifestAssets.single()
            val apkAsset = apkAssets.single()
            if (manifestAsset.optString("state") != "uploaded" ||
                apkAsset.optString("state") != "uploaded"
            ) continue
            val url = manifestAsset.optString("browser_download_url", "")
            val apkUrl = apkAsset.optString("browser_download_url", "")
            if (!validateAssetUrl(url, tag, MANIFEST_ASSET) ||
                !validateAssetUrl(apkUrl, tag, APK_ASSET)
            ) continue
            candidates += publishedAt to url
        }
        return candidates.maxByOrNull { it.first }?.second
            ?: throw IllegalStateException("No published stable HES Android release with the required assets was found.")
    }

    fun validateApkAssetUrl(url: String, version: String): Boolean {
        if (!version.matches(Regex("""^[0-9]+\.[0-9]+\.[0-9]+$"""))) return false
        return validateAssetUrl(url, TAG_PREFIX + version, APK_ASSET)
    }

    private fun validateAssetUrl(url: String, tag: String, assetName: String): Boolean {
        return try {
            val uri = URI(url)
            uri.scheme == "https" &&
                uri.host?.lowercase(Locale.ROOT) == "github.com" &&
                (uri.port == -1 || uri.port == 443) &&
                uri.userInfo == null &&
                uri.query == null &&
                uri.fragment == null &&
                uri.rawPath == "/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/$tag/$assetName"
        } catch (_: Exception) {
            false
        }
    }

    fun validateRedirectTarget(url: String): Boolean {
        return try {
            val uri = URI(url)
            uri.scheme == "https" &&
                uri.host?.lowercase(Locale.ROOT) == "release-assets.githubusercontent.com" &&
                (uri.port == -1 || uri.port == 443) &&
                uri.userInfo == null &&
                uri.fragment == null &&
                !uri.rawPath.isNullOrBlank() &&
                uri.rawPath != "/"
        } catch (_: Exception) {
            false
        }
    }
}
