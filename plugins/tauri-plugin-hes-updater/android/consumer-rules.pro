# Preserve the package-installer callback receiver referenced by the merged manifest.
-keep class app.tauri.hes_updater.UpdateInstallStatusReceiver { *; }

# WorkManager instantiates the periodic worker by class name.
-keep class app.tauri.hes_updater.HesUpdaterBackgroundWorker { *; }
