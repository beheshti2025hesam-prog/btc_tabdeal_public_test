package app.tauri.hes_updater

import android.app.DownloadManager
import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.core.content.pm.PackageInfoCompat
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.File
import java.io.FileInputStream
import java.security.MessageDigest
import java.util.Locale
import java.util.zip.ZipFile

private const val VERIFY_PREFS = "hes_android_updater_v1"
private const val VERIFY_PACKAGE_ID = "com.hes.tradeagent"
private const val VERIFY_DOWNLOAD_ID = "download_id"
private const val VERIFY_VERSION = "version"
private const val VERIFY_VERSION_CODE = "version_code"
private const val VERIFY_SHA256 = "sha256"
private const val VERIFY_FILE = "file_path"
private const val VERIFY_STATE = "state"
private const val VERIFY_TRUSTED_SIGNER = "trusted_signer_sha256"

/**
 * Verifies a completed DownloadManager APK without requiring the app UI to be open.
 * It never starts PackageInstaller; installation remains an explicit user action.
 */
class HesUpdaterApkVerificationWorker(
    context: Context,
    params: WorkerParameters
) : Worker(context, params) {
    override fun doWork(): Result {
        val prefs = applicationContext.getSharedPreferences(VERIFY_PREFS, Context.MODE_PRIVATE)
        val expectedDownloadId = prefs.getLong(VERIFY_DOWNLOAD_ID, -1L)
        val broadcastDownloadId = inputData.getLong(KEY_DOWNLOAD_ID, -1L)
        if (expectedDownloadId <= 0L || expectedDownloadId != broadcastDownloadId) return Result.success()

        val manager = applicationContext.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val status = manager.query(DownloadManager.Query().setFilterById(expectedDownloadId)).use { cursor ->
            if (!cursor.moveToFirst()) return Result.retry()
            cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
        }
        if (status == DownloadManager.STATUS_FAILED) {
            prefs.edit().putString(VERIFY_STATE, "download_failed").apply()
            return Result.success()
        }
        if (status != DownloadManager.STATUS_SUCCESSFUL) return Result.retry()

        return try {
            val filePath = prefs.getString(VERIFY_FILE, null)
                ?: throw SecurityException("Downloaded APK path is missing.")
            val apk = File(filePath)
            if (!apk.isFile || apk.length() <= 0L) {
                throw SecurityException("Downloaded APK is missing or empty.")
            }

            val expectedDigest = prefs.getString(VERIFY_SHA256, null)
                ?: throw SecurityException("Expected APK digest is missing.")
            if (!sha256(apk).equals(expectedDigest, ignoreCase = true)) {
                throw SecurityException("Downloaded APK SHA-256 mismatch.")
            }

            val expectedVersion = prefs.getString(VERIFY_VERSION, null)
                ?: throw SecurityException("Expected APK version is missing.")
            val expectedVersionCode = prefs.getLong(VERIFY_VERSION_CODE, -1L)
            val trustedSigner = normalize(prefs.getString(VERIFY_TRUSTED_SIGNER, null).orEmpty())
            if (expectedVersionCode <= 0L || !trustedSigner.matches(Regex("[A-F0-9]{64}"))) {
                throw SecurityException("Pinned APK version or signer is unavailable.")
            }

            val archive = archivePackageInfo(apk)
                ?: throw SecurityException("Downloaded file is not a valid APK.")
            if (archive.packageName != VERIFY_PACKAGE_ID || archive.versionName != expectedVersion ||
                PackageInfoCompat.getLongVersionCode(archive) != expectedVersionCode
            ) throw SecurityException("Downloaded APK package or version mismatch.")

            val installed = installedPackageInfo()
            val expectedSignerSet = setOf(trustedSigner)
            if (signerFingerprints(archive) != expectedSignerSet ||
                signerFingerprints(installed) != expectedSignerSet
            ) throw SecurityException("Downloaded APK signer does not match the pinned installed signer.")

            ZipFile(apk).use { zip ->
                val entries = zip.entries()
                var hasArm64 = false
                while (entries.hasMoreElements()) {
                    val entry = entries.nextElement()
                    if (!entry.isDirectory && entry.name.startsWith("lib/arm64-v8a/")) hasArm64 = true
                    if (!entry.isDirectory && entry.name.matches(Regex("lib/(armeabi-v7a|x86|x86_64)/.+"))) {
                        throw SecurityException("APK contains an unexpected non-ARM64 native library.")
                    }
                }
                if (!hasArm64) throw SecurityException("APK has no ARM64 native library.")
            }

            prefs.edit().putString(VERIFY_STATE, "verified").apply()
            Log.i(TAG, "Background APK integrity verification succeeded.")
            Result.success()
        } catch (error: SecurityException) {
            prefs.edit().putString(VERIFY_STATE, "verification_failed").apply()
            Log.w(TAG, "Background APK verification rejected: ${error.message}")
            Result.success()
        } catch (error: Exception) {
            Log.w(TAG, "Background APK verification will retry: ${error.message}")
            Result.retry()
        }
    }

    private fun archivePackageInfo(apk: File): PackageInfo? {
        @Suppress("DEPRECATION")
        val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        return applicationContext.packageManager.getPackageArchiveInfo(apk.absolutePath, flags)
    }

    @Suppress("DEPRECATION")
    private fun installedPackageInfo(): PackageInfo {
        val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        return applicationContext.packageManager.getPackageInfo(VERIFY_PACKAGE_ID, flags)
    }

    private fun signerFingerprints(info: PackageInfo): Set<String> {
        val signatures = if (Build.VERSION.SDK_INT >= 28) {
            info.signingInfo?.apkContentsSigners ?: throw SecurityException("APK signer is unavailable.")
        } else {
            @Suppress("DEPRECATION")
            info.signatures ?: throw SecurityException("APK signer is unavailable.")
        }
        if (signatures.isEmpty()) throw SecurityException("APK has no signer.")
        return signatures.map { signature ->
            MessageDigest.getInstance("SHA-256").digest(signature.toByteArray())
                .joinToString("") { "%02X".format(it) }
        }.toSet()
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        FileInputStream(file).use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun normalize(value: String): String =
        value.replace(":", "").replace(" ", "").uppercase(Locale.ROOT)

    companion object {
        private const val TAG = "HESApkVerifyWorker"
        const val UNIQUE_WORK = "hes-android-apk-verification-v1"
        const val KEY_DOWNLOAD_ID = "download_id"
    }
}
