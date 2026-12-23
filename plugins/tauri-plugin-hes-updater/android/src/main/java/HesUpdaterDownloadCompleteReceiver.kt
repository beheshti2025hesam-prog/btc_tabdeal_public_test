package app.tauri.hes_updater

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.app.DownloadManager
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf

/** Starts integrity verification after DownloadManager completes, even if the UI is closed. */
class HesUpdaterDownloadCompleteReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != DownloadManager.ACTION_DOWNLOAD_COMPLETE) return
        val downloadId = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1L)
        if (downloadId <= 0L) return

        val prefs = context.getSharedPreferences("hes_android_updater_v1", Context.MODE_PRIVATE)
        if (prefs.getLong("download_id", -1L) != downloadId ||
            prefs.getString("trusted_signer_sha256", null).isNullOrBlank()
        ) return

        val request = OneTimeWorkRequestBuilder<HesUpdaterApkVerificationWorker>()
            .setInputData(workDataOf(HesUpdaterApkVerificationWorker.KEY_DOWNLOAD_ID to downloadId))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            HesUpdaterApkVerificationWorker.UNIQUE_WORK,
            androidx.work.ExistingWorkPolicy.REPLACE,
            request
        )
    }
}
