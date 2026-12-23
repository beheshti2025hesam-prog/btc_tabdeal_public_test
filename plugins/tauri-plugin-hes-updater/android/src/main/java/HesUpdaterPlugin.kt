package app.tauri.hes_updater

import android.app.Activity
import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings
import android.webkit.WebView
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.security.MessageDigest
import java.net.URL
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.zip.ZipFile
import javax.net.ssl.HttpsURLConnection

private const val PACKAGE_ID = "com.hes.tradeagent"
private const val PREFS = "hes_android_updater_v1"
private const val KEY_DOWNLOAD_ID = "download_id"
private const val KEY_VERSION = "version"
private const val KEY_VERSION_CODE = "version_code"
private const val KEY_SHA256 = "sha256"
private const val KEY_FILE = "file_path"
private const val KEY_STATE = "state"
private const val KEY_BIOMETRIC_ENABLED = "biometric_lock_enabled"
private const val ACTION_INSTALL_STATUS = "com.hes.tradeagent.UPDATE_INSTALL_STATUS"

@InvokeArg
class UpdaterConfig {
    var releaseHost: String = ""
    var trustedSignerSha256: String = ""
    var manifestPublicKeyHex: String = ""
}

@InvokeArg
class BiometricActionArgs {
    lateinit var action: String
}

@InvokeArg
class DownloadUpdateArgs {
    lateinit var downloadUrl: String
    lateinit var sha256: String
    lateinit var version: String
    var versionCode: Long = 0
    lateinit var packageId: String
    lateinit var abi: String
    lateinit var trustedSignerSha256: String
}

@TauriPlugin
class HesUpdaterPlugin(private val activity: Activity) : Plugin(activity) {
    private val io = Executors.newSingleThreadExecutor()
    private lateinit var downloads: DownloadManager
    private var releaseHost: String = ""
    private var trustedSignerSha256: String = ""

    private val downloadReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action != DownloadManager.ACTION_DOWNLOAD_COMPLETE) return
            val completedId = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1L)
            val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            if (completedId <= 0L || completedId != prefs.getLong(KEY_DOWNLOAD_ID, -1L)) return
            io.execute {
                try {
                    verifyAndStore()
                } catch (error: Exception) {
                    prefs.edit().putString(KEY_STATE, "verification_failed").apply()
                }
            }
        }
    }

    override fun load(webView: WebView) {
        downloads = activity.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val config = getConfig(UpdaterConfig::class.java)
        releaseHost = config.releaseHost.trim().lowercase(Locale.ROOT)
        trustedSignerSha256 = normalizeFingerprint(config.trustedSignerSha256)
        schedulePeriodicChecks(config)
        val filter = IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE)
        if (Build.VERSION.SDK_INT >= 33) {
            activity.registerReceiver(downloadReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            activity.registerReceiver(downloadReceiver, filter)
        }
    }


    private fun schedulePeriodicChecks(config: UpdaterConfig) {
        val host = config.releaseHost.trim().lowercase(Locale.ROOT)
        val publicKey = config.manifestPublicKeyHex.trim()
        val signer = normalizeFingerprint(config.trustedSignerSha256)
        if (host.isBlank() || publicKey.isBlank() || signer.isBlank()) {
            WorkManager.getInstance(activity).cancelUniqueWork(HesUpdaterBackgroundWorker.UNIQUE_WORK)
            return
        }
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val request = PeriodicWorkRequestBuilder<HesUpdaterBackgroundWorker>(12, TimeUnit.HOURS)
            .setConstraints(constraints)
            .setInputData(
                androidx.work.workDataOf(
                    HesUpdaterBackgroundWorker.KEY_RELEASE_HOST to host,
                    HesUpdaterBackgroundWorker.KEY_PUBLIC_KEY_HEX to publicKey,
                    HesUpdaterBackgroundWorker.KEY_TRUSTED_SIGNER to signer
                )
            )
            .setBackoffCriteria(
                androidx.work.BackoffPolicy.EXPONENTIAL,
                30,
                TimeUnit.MINUTES
            )
            .build()
        WorkManager.getInstance(activity).enqueueUniquePeriodicWork(
            HesUpdaterBackgroundWorker.UNIQUE_WORK,
            ExistingPeriodicWorkPolicy.UPDATE,
            request
        )
    }

    private fun biometricAuthenticators(): Int =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            BiometricManager.Authenticators.BIOMETRIC_STRONG or
                BiometricManager.Authenticators.DEVICE_CREDENTIAL
        } else {
            BiometricManager.Authenticators.BIOMETRIC_STRONG
        }

    @Command
    fun getBiometricState(invoke: Invoke) {
        try {
            val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val availability = BiometricManager.from(activity).canAuthenticate(biometricAuthenticators())
            val available = availability == BiometricManager.BIOMETRIC_SUCCESS
            invoke.resolveObject(
                JSONObject()
                    .put("available", available)
                    .put("enabled", prefs.getBoolean(KEY_BIOMETRIC_ENABLED, false))
                    .put("reason", if (available) "ready" else availability.toString())
            )
        } catch (error: Exception) {
            invoke.reject(error.message ?: "Could not read Android biometric availability.")
        }
    }

    @Command
    fun authenticateBiometric(invoke: Invoke) {
        val args = try {
            invoke.parseArgs(BiometricActionArgs::class.java)
        } catch (_: Exception) {
            invoke.reject("Invalid biometric action.")
            return
        }
        if (args.action !in setOf("unlock", "enable", "disable")) {
            invoke.reject("Unsupported biometric action.")
            return
        }

        val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (args.action == "unlock" && !prefs.getBoolean(KEY_BIOMETRIC_ENABLED, false)) {
            invoke.reject("Biometric lock is not enabled.")
            return
        }
        val availability = BiometricManager.from(activity).canAuthenticate(biometricAuthenticators())
        if (availability != BiometricManager.BIOMETRIC_SUCCESS) {
            invoke.reject("A supported biometric or device screen lock is not available on this phone.")
            return
        }
        val fragmentActivity = activity as? FragmentActivity
        if (fragmentActivity == null) {
            invoke.reject("The Android activity does not support secure biometric prompts.")
            return
        }

        activity.runOnUiThread {
            try {
                val prompt = BiometricPrompt(
                    fragmentActivity,
                    ContextCompat.getMainExecutor(activity),
                    object : BiometricPrompt.AuthenticationCallback() {
                        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                            val enabled = when (args.action) {
                                "enable" -> true
                                "disable" -> false
                                else -> prefs.getBoolean(KEY_BIOMETRIC_ENABLED, false)
                            }
                            if (args.action == "enable" || args.action == "disable") {
                                prefs.edit().putBoolean(KEY_BIOMETRIC_ENABLED, enabled).apply()
                            }
                            invoke.resolveObject(
                                JSONObject()
                                    .put("authenticated", true)
                                    .put("enabled", enabled)
                            )
                        }

                        override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                            invoke.reject(errString.toString())
                        }
                    }
                )
                val promptBuilder = BiometricPrompt.PromptInfo.Builder()
                    .setTitle("HES Trade Agent")
                    .setSubtitle(
                        when (args.action) {
                            "enable" -> "Confirm to enable biometric app lock"
                            "disable" -> "Confirm to disable biometric app lock"
                            else -> "Unlock HES Trade Agent"
                        }
                    )
                    .setAllowedAuthenticators(biometricAuthenticators())
                if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
                    promptBuilder.setNegativeButtonText("Cancel")
                }
                prompt.authenticate(promptBuilder.build())
            } catch (error: Exception) {
                invoke.reject(error.message ?: "Could not start Android biometric authentication.")
            }
        }
    }

    @Command
    fun fetchManifest(invoke: Invoke) {
        io.execute {
            var connection: HttpsURLConnection? = null
            try {
                ensureTrustConfiguration()
                if (!releaseHost.matches(Regex("""[a-z0-9.-]+""")) ||
                    releaseHost.startsWith(".") ||
                    releaseHost.endsWith(".") ||
                    releaseHost.contains("..")
                ) {
                    throw SecurityException("The pinned HES release hostname is invalid.")
                }

                val manifestUrl = URL("https://$releaseHost/android/stable/manifest.json")
                connection = manifestUrl.openConnection() as HttpsURLConnection
                connection.instanceFollowRedirects = false
                connection.connectTimeout = 10_000
                connection.readTimeout = 15_000
                connection.requestMethod = "GET"
                connection.setRequestProperty("Accept", "application/json")

                if (connection.responseCode != HttpsURLConnection.HTTP_OK) {
                    throw IllegalStateException("HES release manifest request failed with HTTP ${connection.responseCode}.")
                }
                if (connection.contentLengthLong > 262_144L) {
                    throw SecurityException("HES release manifest exceeds the size limit.")
                }
                val rawManifest = connection.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
                    val output = StringBuilder()
                    val buffer = CharArray(4096)
                    while (true) {
                        val count = reader.read(buffer)
                        if (count < 0) break
                        output.append(buffer, 0, count)
                        if (output.length > 262_144) {
                            throw SecurityException("HES release manifest exceeds the size limit.")
                        }
                    }
                    output.toString()
                }
                JSONObject(rawManifest)
                invoke.resolve(JSObject().put("signedManifestJson", rawManifest))
            } catch (error: Exception) {
                invoke.reject(error.message ?: "Could not fetch the signed HES release manifest.")
            } finally {
                connection?.disconnect()
            }
        }
    }

    @Command
    fun downloadUpdate(invoke: Invoke) {
        val args = try {
            invoke.parseArgs(DownloadUpdateArgs::class.java)
        } catch (error: Exception) {
            invoke.reject("Invalid update request.")
            return
        }

        io.execute {
            try {
                ensureTrustConfiguration()
                validateDownloadRequest(args)
                val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                val previousId = prefs.getLong(KEY_DOWNLOAD_ID, -1L)
                if (previousId > 0L && isDownloadActive(previousId)) {
                    invoke.resolveObject(statusObject("downloading", previousId, null))
                    return@execute
                }

                val fileName = "hes-update-${args.versionCode}.apk"
                val destination = File(
                    activity.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
                        ?: throw IllegalStateException("App download directory is unavailable."),
                    fileName
                )
                if (destination.exists() && !destination.delete()) {
                    throw IllegalStateException("Could not replace the previous incomplete APK.")
                }

                val request = DownloadManager.Request(Uri.parse(args.downloadUrl))
                    .setTitle("HES Trade Agent update")
                    .setDescription("Downloading version ${args.version}")
                    .setMimeType("application/vnd.android.package-archive")
                    .setAllowedOverMetered(true)
                    .setAllowedOverRoaming(false)
                    .setNotificationVisibility(
                        DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                    )
                    .setDestinationInExternalFilesDir(
                        activity,
                        Environment.DIRECTORY_DOWNLOADS,
                        fileName
                    )

                val id = downloads.enqueue(request)
                prefs.edit()
                    .putLong(KEY_DOWNLOAD_ID, id)
                    .putString(KEY_VERSION, args.version)
                    .putLong(KEY_VERSION_CODE, args.versionCode)
                    .putString(KEY_SHA256, args.sha256.lowercase(Locale.ROOT))
                    .putString(KEY_FILE, destination.absolutePath)
                    .putString(KEY_STATE, "downloading")
                    .apply()
                invoke.resolveObject(statusObject("downloading", id, null))
            } catch (error: Exception) {
                invoke.reject(error.message ?: "Could not start the background download.")
            }
        }
    }

    @Command
    fun getUpdateStatus(invoke: Invoke) {
        io.execute {
            try {
                val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                val id = prefs.getLong(KEY_DOWNLOAD_ID, -1L)
                if (id > 0L) {
                    val candidateCode = prefs.getLong(KEY_VERSION_CODE, 0L)
                    if (candidateCode > 0L && installedVersionCode() >= candidateCode) {
                        prefs.edit().putString(KEY_STATE, "installed").apply()
                    } else {
                        val status = queryDownloadStatus(id)
                        when (status) {
                        DownloadManager.STATUS_SUCCESSFUL -> verifyAndStore()
                        DownloadManager.STATUS_FAILED -> prefs.edit().putString(KEY_STATE, "download_failed").apply()
                        DownloadManager.STATUS_RUNNING,
                        DownloadManager.STATUS_PENDING,
                        DownloadManager.STATUS_PAUSED -> prefs.edit().putString(KEY_STATE, "downloading").apply()
                            else -> prefs.edit().putString(KEY_STATE, "download_failed").apply()
                        }
                    }
                }
                val state = prefs.getString(KEY_STATE, "idle") ?: "idle"
                invoke.resolveObject(
                    statusObject(
                        state,
                        id,
                        prefs.getString(KEY_VERSION, null)
                    ).put("versionCode", prefs.getLong(KEY_VERSION_CODE, 0L))
                )
            } catch (error: Exception) {
                val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                prefs.edit().putString(KEY_STATE, "verification_failed").apply()
                val id = prefs.getLong(KEY_DOWNLOAD_ID, -1L)
                invoke.resolveObject(statusObject("verification_failed", id, prefs.getString(KEY_VERSION, null)))
            }
        }
    }

    @Command
    fun installUpdate(invoke: Invoke) {
        io.execute {
            try {
                ensureTrustConfiguration()
                val verification = verifyAndStore()
                if (!verification.verified) {
                    throw SecurityException("The APK has not passed all integrity checks.")
                }

                if (Build.VERSION.SDK_INT >= 26 && !activity.packageManager.canRequestPackageInstalls()) {
                    val settings = Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:$PACKAGE_ID")
                    ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    activity.startActivity(settings)
                    invoke.resolveObject(
                        JSONObject()
                            .put("state", "permission_required")
                            .put("message", "Allow HES to request installation, then tap Install again.")
                    )
                    return@execute
                }

                val apk = File(verification.filePath)
                val installer = activity.packageManager.packageInstaller
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(PACKAGE_ID)
                params.setSize(apk.length())
                val sessionId = installer.createSession(params)
                installer.openSession(sessionId).use { session ->
                    FileInputStream(apk).use { input ->
                        session.openWrite("hes-update.apk", 0, apk.length()).use { output ->
                            input.copyTo(output)
                            session.fsync(output)
                        }
                    }
                    val callback = Intent(activity, UpdateInstallStatusReceiver::class.java)
                        .setAction(ACTION_INSTALL_STATUS)
                    val flags = PendingIntentFlags.mutableUpdateCurrent()
                    val pending = android.app.PendingIntent.getBroadcast(
                        activity,
                        sessionId,
                        callback,
                        flags
                    )
                    session.commit(pending.intentSender)
                }
                invoke.resolveObject(
                    JSONObject()
                        .put("state", "installer_opened")
                        .put("version", verification.version)
                        .put("message", "Android will ask the user to confirm installation.")
                )
            } catch (error: Exception) {
                invoke.reject(error.message ?: "Could not open the Android installer.")
            }
        }
    }

    private fun ensureTrustConfiguration() {
        if (releaseHost.isBlank() || trustedSignerSha256.isBlank()) {
            throw SecurityException("The signed Android update channel is not configured.")
        }
        val installed = packageInfo(PACKAGE_ID)
        val installedSigners = signerFingerprints(installed)
        if (installedSigners != setOf(trustedSignerSha256)) {
            throw SecurityException("Installed HES signing certificate does not match the pinned release certificate.")
        }
    }

    private fun validateDownloadRequest(args: DownloadUpdateArgs) {
        if (args.packageId != PACKAGE_ID || args.abi != "arm64-v8a") {
            throw SecurityException("Update package identity or ABI mismatch.")
        }
        if (normalizeFingerprint(args.trustedSignerSha256) != trustedSignerSha256) {
            throw SecurityException("Update signer does not match the pinned release configuration.")
        }
        if (!args.version.matches(Regex("""[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?"""))) {
            throw IllegalArgumentException("Invalid update version.")
        }
        if (args.versionCode <= installedVersionCode()) {
            throw SecurityException("Downgrade or non-increasing Android versionCode rejected.")
        }
        if (!args.sha256.matches(Regex("""[A-Fa-f0-9]{64}"""))) {
            throw IllegalArgumentException("Invalid SHA-256 digest.")
        }
        val uri = Uri.parse(args.downloadUrl)
        if (uri.scheme != "https" ||
            uri.host?.lowercase(Locale.ROOT) != releaseHost ||
            (uri.port != -1 && uri.port != 443) ||
            uri.userInfo != null ||
            uri.query != null ||
            uri.fragment != null ||
            uri.path.isNullOrBlank() ||
            uri.path == "/"
        ) {
            throw SecurityException("APK URL is outside the pinned HTTPS release origin.")
        }
    }

    private data class Verification(
        val verified: Boolean,
        val filePath: String,
        val version: String
    )

    private fun verifyAndStore(): Verification {
        val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val filePath = prefs.getString(KEY_FILE, null)
            ?: throw IllegalStateException("No downloaded APK is recorded.")
        val file = File(filePath)
        if (!file.isFile || file.length() <= 0L) {
            throw IllegalStateException("Downloaded APK is missing or empty.")
        }

        val expectedDigest = prefs.getString(KEY_SHA256, null)
            ?: throw SecurityException("Expected APK digest is missing.")
        if (!sha256(file).equals(expectedDigest, ignoreCase = true)) {
            prefs.edit().putString(KEY_STATE, "digest_mismatch").apply()
            throw SecurityException("Downloaded APK SHA-256 mismatch.")
        }

        val archive = archivePackageInfo(file)
            ?: throw SecurityException("Downloaded file is not a valid APK.")
        if (archive.packageName != PACKAGE_ID) {
            throw SecurityException("Downloaded APK package ID mismatch.")
        }
        val candidateVersionCode = packageVersionCode(archive)
        val expectedVersion = prefs.getString(KEY_VERSION, "") ?: ""
        if (archive.versionName != expectedVersion) {
            throw SecurityException("APK versionName does not match the signed release manifest.")
        }
        if (candidateVersionCode != prefs.getLong(KEY_VERSION_CODE, -1L) ||
            candidateVersionCode <= installedVersionCode()
        ) {
            throw SecurityException("APK versionCode mismatch or downgrade.")
        }

        val archiveSigners = signerFingerprints(archive)
        val installedSigners = signerFingerprints(packageInfo(PACKAGE_ID))
        if (archiveSigners != setOf(trustedSignerSha256) || archiveSigners != installedSigners) {
            throw SecurityException("APK signing certificate differs from the installed trusted certificate.")
        }
        ensureArm64NativeLibrary(file)

        val version = prefs.getString(KEY_VERSION, "") ?: ""
        prefs.edit().putString(KEY_STATE, "verified").apply()
        return Verification(true, file.absolutePath, version)
    }

    private fun ensureArm64NativeLibrary(apk: File) {
        ZipFile(apk).use { zip ->
            val hasArm64 = zip.entries().asSequence().any {
                !it.isDirectory && it.name.startsWith("lib/arm64-v8a/")
            }
            if (!hasArm64) throw SecurityException("APK does not contain ARM64 native libraries.")
            val hasOtherAbi = zip.entries().asSequence().any {
                !it.isDirectory && it.name.matches(Regex("""lib/(armeabi-v7a|x86|x86_64)/.+"""))
            }
            if (hasOtherAbi) throw SecurityException("APK contains an unexpected non-ARM64 native library.")
        }
    }

    private fun archivePackageInfo(file: File): PackageInfo? {
        @Suppress("DEPRECATION")
        val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        return activity.packageManager.getPackageArchiveInfo(file.absolutePath, flags)
    }

    private fun packageInfo(packageName: String): PackageInfo {
        @Suppress("DEPRECATION")
        val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        return activity.packageManager.getPackageInfo(packageName, flags)
    }

    private fun signerFingerprints(info: PackageInfo): Set<String> {
        val signatures = if (Build.VERSION.SDK_INT >= 28) {
            info.signingInfo?.apkContentsSigners
                ?: throw SecurityException("APK signing information is unavailable.")
        } else {
            @Suppress("DEPRECATION")
            info.signatures ?: throw SecurityException("APK signing certificate is unavailable.")
        }
        if (signatures.isEmpty()) throw SecurityException("APK has no signing certificate.")
        return signatures.map { signature ->
            MessageDigest.getInstance("SHA-256")
                .digest(signature.toByteArray())
                .joinToString("") { "%02X".format(it) }
        }.toSet()
    }

    private fun installedVersionCode(): Long = packageVersionCode(packageInfo(PACKAGE_ID))

    private fun packageVersionCode(info: PackageInfo): Long {
        return if (Build.VERSION.SDK_INT >= 28) {
            info.longVersionCode
        } else {
            @Suppress("DEPRECATION")
            info.versionCode.toLong()
        }
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        FileInputStream(file).use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read < 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun queryDownloadStatus(id: Long): Int {
        val cursor = downloads.query(DownloadManager.Query().setFilterById(id))
        cursor.use {
            if (!it.moveToFirst()) return -1
            return it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
        }
    }

    private fun isDownloadActive(id: Long): Boolean =
        queryDownloadStatus(id) in setOf(
            DownloadManager.STATUS_PENDING,
            DownloadManager.STATUS_RUNNING,
            DownloadManager.STATUS_PAUSED
        )

    private fun statusObject(state: String, id: Long, version: String?): JSObject =
        JSObject()
            .put("state", state)
            .put("downloadId", id)
            .put("version", version ?: JSONObject.NULL)
            .put("canInstall", state == "verified")
            .put("installedVersionName", packageInfo(PACKAGE_ID).versionName ?: "")

    private fun normalizeFingerprint(value: String): String =
        value.replace(":", "").replace(" ", "").uppercase(Locale.ROOT)

    override fun onDestroy() {
        try {
            activity.unregisterReceiver(downloadReceiver)
        } catch (_: Exception) {
        }
        io.shutdown()
        super.onDestroy()
    }
}

private object PendingIntentFlags {
    fun mutableUpdateCurrent(): Int {
        val update = android.app.PendingIntent.FLAG_UPDATE_CURRENT
        return if (Build.VERSION.SDK_INT >= 31) update or android.app.PendingIntent.FLAG_MUTABLE else update
    }
}
