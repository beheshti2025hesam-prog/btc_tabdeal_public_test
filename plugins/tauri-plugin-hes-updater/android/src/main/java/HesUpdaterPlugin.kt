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
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.concurrent.Executors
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
private const val ACTION_INSTALL_STATUS = "com.hes.tradeagent.UPDATE_INSTALL_STATUS"

@InvokeArg
class UpdaterConfig {
    var releaseHost: String = ""
    var trustedSignerSha256: String = ""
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
        val filter = IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE)
        if (Build.VERSION.SDK_INT >= 33) {
            activity.registerReceiver(downloadReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            activity.registerReceiver(downloadReceiver, filter)
        }
    }

    @Command
    fun fetchManifest(invoke: Invoke) {
        io.execute {
            try {
                ensureTrustConfiguration()
                val apiUrl = "https://api.github.com/repos/${GitHubReleasePolicy.REPOSITORY}/releases?per_page=100"
                val releases = fetchHttpsBytes(
                    apiUrl,
                    1_048_576,
                    allowAssetRedirect = false,
                    expectedInitialHost = "api.github.com"
                )
                val manifestUrl = GitHubReleasePolicy.latestManifestAssetUrl(
                    String(releases.bytes, Charsets.UTF_8)
                )
                val manifest = fetchHttpsBytes(
                    manifestUrl,
                    262_144,
                    allowAssetRedirect = true,
                    expectedInitialHost = "github.com"
                )
                val rawManifest = String(manifest.bytes, Charsets.UTF_8)
                JSONObject(rawManifest)
                invoke.resolve(JSObject().put("signedManifestJson", rawManifest))
            } catch (error: Exception) {
                invoke.reject(error.message ?: "Could not fetch the signed HES release manifest.")
            }
        }
    }

    private data class HttpBody(val bytes: ByteArray)

    /**
     * GitHub's public Releases API is queried without credentials. Asset redirects
     * are followed manually and only to the exact GitHub release-asset CDN host.
     */
    private fun fetchHttpsBytes(
        startUrl: String,
        maxBytes: Int,
        allowAssetRedirect: Boolean,
        expectedInitialHost: String
    ): HttpBody {
        var current = URL(startUrl)
        val visited = mutableSetOf<String>()
        for (hop in 0..3) {
            val uri = current.toURI()
            val host = uri.host?.lowercase(Locale.ROOT)
                ?: throw SecurityException("GitHub returned an invalid release URL.")
            if (uri.scheme != "https" ||
                uri.userInfo != null ||
                uri.fragment != null ||
                (uri.port != -1 && uri.port != 443)
            ) {
                throw SecurityException("GitHub release transport must remain on HTTPS.")
            }
            val hostAllowed = if (hop == 0) {
                host == expectedInitialHost
            } else {
                allowAssetRedirect && GitHubReleasePolicy.validateRedirectTarget(current.toExternalForm())
            }
            if (!hostAllowed || !visited.add(current.toExternalForm())) {
                throw SecurityException("GitHub release redirect is outside the approved host allowlist.")
            }

            val connection = current.openConnection() as HttpsURLConnection
            try {
                connection.instanceFollowRedirects = false
                connection.connectTimeout = 10_000
                connection.readTimeout = 15_000
                connection.requestMethod = "GET"
                connection.setRequestProperty("Accept", if (expectedInitialHost == "api.github.com") {
                    "application/vnd.github+json"
                } else {
                    "application/octet-stream"
                })
                connection.setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
                connection.setRequestProperty("User-Agent", "HES-Trade-Agent-Android-Updater")

                val status = connection.responseCode
                if (status in setOf(301, 302, 303, 307, 308)) {
                    if (!allowAssetRedirect || hop == 3) {
                        throw SecurityException("GitHub release redirect limit or policy rejected the response.")
                    }
                    val location = connection.getHeaderField("Location")
                        ?: throw SecurityException("GitHub release redirect did not include a destination.")
                    val next = URL(current, location)
                    if (!GitHubReleasePolicy.validateRedirectTarget(next.toExternalForm())) {
                        throw SecurityException("GitHub release redirect target is not approved.")
                    }
                    current = next
                    continue
                }
                if (status != HttpsURLConnection.HTTP_OK) {
                    throw IllegalStateException("GitHub release request failed with HTTP $status.")
                }
                if (connection.contentLengthLong > maxBytes.toLong()) {
                    throw SecurityException("GitHub release response exceeds the size limit.")
                }
                val output = ByteArrayOutputStream()
                connection.inputStream.use { input ->
                    val buffer = ByteArray(4096)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        if (output.size() + count > maxBytes) {
                            throw SecurityException("GitHub release response exceeds the size limit.")
                        }
                        output.write(buffer, 0, count)
                    }
                }
                if (allowAssetRedirect &&
                    host !in setOf("github.com", "release-assets.githubusercontent.com")
                ) {
                    throw SecurityException("GitHub release asset resolved to an unapproved host.")
                }
                return HttpBody(output.toByteArray())
            } finally {
                connection.disconnect()
            }
        }
        throw SecurityException("GitHub release redirect chain was not completed.")
    }

    /**
     * Resolve the APK's signed browser URL before DownloadManager receives it.
     * The final CDN URL may contain a short-lived query token; it is never logged
     * or persisted by HES and is accepted only from the exact approved CDN host.
     */
    private fun resolveReleaseAssetUrl(startUrl: String): String {
        var current = URL(startUrl)
        val visited = mutableSetOf<String>()
        for (hop in 0..3) {
            val uri = current.toURI()
            val host = uri.host?.lowercase(Locale.ROOT)
                ?: throw SecurityException("APK download URL has no valid host.")
            if (uri.scheme != "https" ||
                host !in setOf("github.com", "release-assets.githubusercontent.com") ||
                uri.userInfo != null ||
                uri.fragment != null ||
                (uri.port != -1 && uri.port != 443) ||
                !visited.add(current.toExternalForm())
            ) {
                throw SecurityException("APK download URL is outside the approved GitHub transport.")
            }
            if (hop > 0 && !GitHubReleasePolicy.validateRedirectTarget(current.toExternalForm())) {
                throw SecurityException("APK redirect host is not approved.")
            }
            val connection = current.openConnection() as HttpsURLConnection
            try {
                connection.instanceFollowRedirects = false
                connection.connectTimeout = 10_000
                connection.readTimeout = 15_000
                connection.requestMethod = "GET"
                connection.setRequestProperty("Range", "bytes=0-0")
                connection.setRequestProperty("User-Agent", "HES-Trade-Agent-Android-Updater")
                val status = connection.responseCode
                if (status == HttpsURLConnection.HTTP_OK || status == 206) {
                    if (host == "release-assets.githubusercontent.com" ||
                        host == "github.com"
                    ) {
                        return current.toExternalForm()
                    }
                }
                if (status in setOf(301, 302, 303, 307, 308)) {
                    if (hop == 3) throw SecurityException("APK redirect chain exceeded the hop limit.")
                    val location = connection.getHeaderField("Location")
                        ?: throw SecurityException("APK redirect did not include a destination.")
                    val next = URL(current, location)
                    if (!GitHubReleasePolicy.validateRedirectTarget(next.toExternalForm())) {
                        throw SecurityException("APK redirect target is not approved.")
                    }
                    current = next
                    continue
                }
                throw IllegalStateException("GitHub APK asset could not be resolved (HTTP $status).")
            } finally {
                connection.disconnect()
            }
        }
        throw SecurityException("GitHub APK redirect chain was not completed.")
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

                val resolvedDownloadUrl = resolveReleaseAssetUrl(args.downloadUrl)
                val request = DownloadManager.Request(Uri.parse(resolvedDownloadUrl))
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
        if (releaseHost != "github.com" ||
            !GitHubReleasePolicy.validateApkAssetUrl(args.downloadUrl, args.version)
        ) {
            throw SecurityException("APK URL does not identify the expected signed HES GitHub release asset.")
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
