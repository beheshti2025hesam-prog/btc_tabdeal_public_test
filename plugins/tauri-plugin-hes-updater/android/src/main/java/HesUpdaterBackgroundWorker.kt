package app.tauri.hes_updater

import android.app.DownloadManager
import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.util.Log
import androidx.core.content.pm.PackageInfoCompat
import androidx.work.Worker
import androidx.work.WorkerParameters
import net.i2p.crypto.eddsa.EdDSAEngine
import net.i2p.crypto.eddsa.EdDSAPublicKey
import net.i2p.crypto.eddsa.spec.EdDSANamedCurveTable
import net.i2p.crypto.eddsa.spec.EdDSAPublicKeySpec
import org.json.JSONObject
import java.io.File
import java.net.URL
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection

private const val WORKER_PREFS = "hes_android_updater_v1"
private const val WORKER_PACKAGE_ID = "com.hes.tradeagent"
private const val PREF_DOWNLOAD_ID = "download_id"
private const val PREF_VERSION = "version"
private const val PREF_VERSION_CODE = "version_code"
private const val PREF_SHA256 = "sha256"
private const val PREF_FILE = "file_path"
private const val PREF_STATE = "state"
private const val PREF_TRUSTED_SIGNER = "trusted_signer_sha256"

class HesUpdaterBackgroundWorker(
    context: Context,
    params: WorkerParameters
) : Worker(context, params) {

    override fun doWork(): Result {
        val releaseHost = inputData.getString(KEY_RELEASE_HOST)?.trim()?.lowercase(Locale.ROOT).orEmpty()
        val publicKeyHex = inputData.getString(KEY_PUBLIC_KEY_HEX)?.trim().orEmpty()
        val trustedSigner = normalizeFingerprint(inputData.getString(KEY_TRUSTED_SIGNER).orEmpty())
        if (!isValidHost(releaseHost) || !isHex(publicKeyHex, 64) || !isHex(trustedSigner, 64)) {
            return Result.success()
        }

        return try {
            ensureInstalledSigner(trustedSigner)
            val signedEnvelope = fetchManifest(releaseHost)
            val manifest = verifyAndParseManifest(signedEnvelope, publicKeyHex)
            validateManifest(manifest, releaseHost)

            val packageInfo = installedPackageInfo()
            val installedCode = PackageInfoCompat.getLongVersionCode(packageInfo)
            val candidateCode = manifest.getLong("version_code")
            if (candidateCode <= installedCode) return Result.success()

            val prefs = applicationContext.getSharedPreferences(WORKER_PREFS, Context.MODE_PRIVATE)
            val previousId = prefs.getLong(PREF_DOWNLOAD_ID, -1L)
            if (previousId > 0L && downloadStatus(previousId) in setOf(
                    DownloadManager.STATUS_PENDING,
                    DownloadManager.STATUS_RUNNING,
                    DownloadManager.STATUS_PAUSED,
                    DownloadManager.STATUS_SUCCESSFUL
                )
            ) {
                return Result.success()
            }

            val version = manifest.getString("version")
            val fileName = "hes-update-$candidateCode.apk"
            val destination = File(
                applicationContext.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                    ?: return Result.retry(),
                fileName
            )
            if (destination.exists() && !destination.delete()) return Result.retry()

            val request = DownloadManager.Request(Uri.parse(manifest.getString("download_url")))
                .setTitle("HES Trade Agent update")
                .setDescription("Downloading version $version")
                .setMimeType("application/vnd.android.package-archive")
                .setAllowedOverMetered(true)
                .setAllowedOverRoaming(false)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalFilesDir(
                    applicationContext,
                    Environment.DIRECTORY_DOWNLOADS,
                    fileName
                )
            val manager = applicationContext.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
            val id = manager.enqueue(request)
            prefs.edit()
                .putLong(PREF_DOWNLOAD_ID, id)
                .putString(PREF_VERSION, version)
                .putLong(PREF_VERSION_CODE, candidateCode)
                .putString(PREF_SHA256, manifest.getString("sha256").lowercase(Locale.ROOT))
                .putString(PREF_TRUSTED_SIGNER, trustedSigner)
                .putString(PREF_FILE, destination.absolutePath)
                .putString(PREF_STATE, "downloading")
                .apply()
            Result.success()
        } catch (error: SecurityException) {
            // Reject this release, but keep the periodic schedule alive for the next interval.
            Log.w(TAG, "Background update metadata rejected: ${error.message}")
            Result.success()
        } catch (_: Exception) {
            Result.retry()
        }
    }

    private fun fetchManifest(host: String): String {
        val connection = URL("https://$host/android/stable/manifest.json")
            .openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.requestMethod = "GET"
            connection.setRequestProperty("Accept", "application/json")
            if (connection.responseCode != HttpsURLConnection.HTTP_OK) {
                throw IllegalStateException("Manifest request failed.")
            }
            if (connection.contentLengthLong > MAX_MANIFEST_BYTES) {
                throw SecurityException("Manifest exceeds the size limit.")
            }
            return connection.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
                val output = StringBuilder()
                val buffer = CharArray(4096)
                while (true) {
                    val count = reader.read(buffer)
                    if (count < 0) break
                    output.append(buffer, 0, count)
                    if (output.length > MAX_MANIFEST_BYTES) {
                        throw SecurityException("Manifest exceeds the size limit.")
                    }
                }
                output.toString()
            }
        } finally {
            connection.disconnect()
        }
    }

    private fun verifyAndParseManifest(raw: String, publicKeyHex: String): JSONObject {
        val envelope = JSONObject(raw)
        if (envelope.keys().asSequence().toSet() != setOf("manifest", "signature_hex")) {
            throw SecurityException("Unexpected signed manifest fields.")
        }
        val manifest = envelope.getJSONObject("manifest")
        val expectedFields = setOf(
            "version", "version_code", "package_id", "abi",
            "download_url", "sha256", "release_notes", "published_at"
        )
        if (manifest.keys().asSequence().toSet() != expectedFields) {
            throw SecurityException("Unexpected release metadata fields.")
        }
        val canonical = canonicalManifest(manifest)
        val publicKeyBytes = decodeHex(publicKeyHex)
        val signatureBytes = decodeHex(envelope.getString("signature_hex"))
        if (signatureBytes.size != 64) throw SecurityException("Invalid manifest signature.")
        val curve = EdDSANamedCurveTable.getByName("Ed25519")
            ?: throw SecurityException("Ed25519 is unavailable.")
        val publicKey = EdDSAPublicKey(EdDSAPublicKeySpec(publicKeyBytes, curve))
        val verifier = EdDSAEngine()
        verifier.initVerify(publicKey)
        verifier.update(canonical.toByteArray(Charsets.UTF_8))
        if (!verifier.verify(signatureBytes)) {
            throw SecurityException("Manifest signature verification failed.")
        }
        return manifest
    }

    // Field order exactly matches the Rust UpdateManifest struct serialization.
    private fun canonicalManifest(manifest: JSONObject): String {
        val version = requiredString(manifest, "version")
        val versionCode = requiredLong(manifest, "version_code")
        val packageId = requiredString(manifest, "package_id")
        val abi = requiredString(manifest, "abi")
        val downloadUrl = requiredString(manifest, "download_url")
        val sha256 = requiredString(manifest, "sha256")
        val releaseNotes = requiredString(manifest, "release_notes")
        val publishedAt = requiredLong(manifest, "published_at")
        return "{\"version\":${JSONObject.quote(version)},\"version_code\":$versionCode," +
            "\"package_id\":${JSONObject.quote(packageId)},\"abi\":${JSONObject.quote(abi)}," +
            "\"download_url\":${JSONObject.quote(downloadUrl)},\"sha256\":${JSONObject.quote(sha256)}," +
            "\"release_notes\":${JSONObject.quote(releaseNotes)},\"published_at\":$publishedAt}"
    }

    private fun validateManifest(manifest: JSONObject, host: String) {
        val version = requiredString(manifest, "version")
        if (!version.matches(Regex("""[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?"""))) {
            throw SecurityException("Invalid semantic version.")
        }
        if (requiredString(manifest, "package_id") != WORKER_PACKAGE_ID ||
            requiredString(manifest, "abi") != "arm64-v8a"
        ) throw SecurityException("Release package identity or ABI mismatch.")
        if (!isHex(requiredString(manifest, "sha256"), 64)) {
            throw SecurityException("Invalid release digest.")
        }
        if (requiredLong(manifest, "version_code") <= 0L || requiredLong(manifest, "published_at") <= 0L) {
            throw SecurityException("Invalid release version metadata.")
        }
        val uri = Uri.parse(requiredString(manifest, "download_url"))
        if (uri.scheme != "https" || uri.host?.lowercase(Locale.ROOT) != host ||
            (uri.port != -1 && uri.port != 443) || uri.userInfo != null ||
            uri.query != null || uri.fragment != null || uri.path.isNullOrBlank() || uri.path == "/"
        ) throw SecurityException("APK URL is outside the pinned HTTPS release origin.")
    }

    private fun ensureInstalledSigner(trustedSigner: String) {
        val info = installedPackageInfo()
        if (signerFingerprints(info) != setOf(trustedSigner)) {
            throw SecurityException("Installed HES signer does not match the pinned release signer.")
        }
    }

    @Suppress("DEPRECATION")
    private fun installedPackageInfo(): PackageInfo {
        val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        return applicationContext.packageManager.getPackageInfo(WORKER_PACKAGE_ID, flags)
    }

    private fun signerFingerprints(info: PackageInfo): Set<String> {
        val signatures = if (Build.VERSION.SDK_INT >= 28) {
            info.signingInfo?.apkContentsSigners ?: throw SecurityException("Installed signer unavailable.")
        } else {
            @Suppress("DEPRECATION")
            info.signatures ?: throw SecurityException("Installed signer unavailable.")
        }
        if (signatures.isEmpty()) throw SecurityException("Installed package has no signer.")
        return signatures.map {
            MessageDigest.getInstance("SHA-256").digest(it.toByteArray())
                .joinToString("") { byte -> "%02X".format(byte) }
        }.toSet()
    }

    private fun downloadStatus(id: Long): Int {
        val manager = applicationContext.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        manager.query(DownloadManager.Query().setFilterById(id)).use { cursor ->
            if (!cursor.moveToFirst()) return -1
            return cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
        }
    }

    private fun requiredString(json: JSONObject, key: String): String {
        val value = json.get(key)
        if (value !is String || value.isBlank()) throw SecurityException("Invalid manifest field: $key")
        return value
    }

    private fun requiredLong(json: JSONObject, key: String): Long {
        val value = json.get(key)
        if (value !is Number) throw SecurityException("Invalid manifest field: $key")
        return value.toLong().also {
            if (value.toDouble() != it.toDouble()) throw SecurityException("Invalid integer field: $key")
        }
    }

    private fun decodeHex(value: String): ByteArray {
        if (value.length % 2 != 0 || !value.matches(Regex("[A-Fa-f0-9]+"))) {
            throw SecurityException("Invalid hexadecimal value.")
        }
        return ByteArray(value.length / 2) { index ->
            value.substring(index * 2, index * 2 + 2).toInt(16).toByte()
        }
    }

    private fun isHex(value: String, length: Int): Boolean =
        value.length == length && value.matches(Regex("[A-Fa-f0-9]+"))

    private fun normalizeFingerprint(value: String): String =
        value.replace(":", "").replace(" ", "").uppercase(Locale.ROOT)

    private fun isValidHost(host: String): Boolean =
        host.matches(Regex("[a-z0-9.-]+")) && !host.startsWith(".") &&
            !host.endsWith(".") && !host.contains("..")

    companion object {
        private const val TAG = "HESUpdaterWorker"
        const val UNIQUE_WORK = "hes-android-periodic-update-check-v1"
        const val KEY_RELEASE_HOST = "release_host"
        const val KEY_PUBLIC_KEY_HEX = "manifest_public_key_hex"
        const val KEY_TRUSTED_SIGNER = "trusted_signer_sha256"
        private const val MAX_MANIFEST_BYTES = 262_144
    }
}
