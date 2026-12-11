package com.savesync.mobile

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import androidx.documentfile.provider.DocumentFile
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "com.savesync.mobile/saf"
        private const val REQ_PICK_TREE = 4091
    }

    private var pendingPickResult: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "pickDirectory" -> handlePickDirectory(result)
                    "readTreeFiles" -> handleReadTreeFiles(call, result)
                    "backupTreeFiles" -> handleBackupTreeFiles(call, result)
                    "writeTreeFiles" -> handleWriteTreeFiles(call, result)
                    else -> result.notImplemented()
                }
            }
    }

    private fun handlePickDirectory(result: MethodChannel.Result) {
        if (pendingPickResult != null) {
            result.error("BUSY", "Directory picker already active", null)
            return
        }
        pendingPickResult = result
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
            addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or
                    Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PREFIX_URI_PERMISSION
            )
        }
        startActivityForResult(intent, REQ_PICK_TREE)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_PICK_TREE) {
            val callback = pendingPickResult ?: return
            pendingPickResult = null

            val uri: Uri? = data?.data
            if (resultCode != Activity.RESULT_OK || uri == null) {
                callback.success(null)
                return
            }

            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or
                Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            try {
                contentResolver.takePersistableUriPermission(uri, flags)
            } catch (_: SecurityException) {
                // Best effort; some document providers grant session-only permissions.
            }

            val doc = DocumentFile.fromTreeUri(this, uri)
            callback.success(
                mapOf(
                    "uri" to uri.toString(),
                    "displayName" to (doc?.name ?: uri.lastPathSegment ?: "Folder")
                )
            )
        }
    }

    private fun handleReadTreeFiles(call: MethodCall, result: MethodChannel.Result) {
        val treeUriStr = call.argument<String>("treeUri")
        if (treeUriStr.isNullOrBlank()) {
            result.error("ARG_ERROR", "Missing treeUri", null)
            return
        }
        val root = DocumentFile.fromTreeUri(this, Uri.parse(treeUriStr))
        if (root == null || !root.exists()) {
            result.error("NOT_FOUND", "SAF tree URI is not accessible", null)
            return
        }

        val collected = mutableListOf<Map<String, Any>>()
        collectFilesRecursive(root, "", collected)
        result.success(collected)
    }

    private fun collectFilesRecursive(
        dir: DocumentFile,
        prefix: String,
        out: MutableList<Map<String, Any>>
    ) {
        for (child in dir.listFiles()) {
            val name = child.name ?: continue
            if (name == ".savesync_backups" || name == "backups" || name.endsWith(".bak")) {
                continue
            }
            val relPath = if (prefix.isEmpty()) name else "$prefix/$name"
            if (child.isDirectory) {
                collectFilesRecursive(child, relPath, out)
            } else if (child.isFile) {
                val bytes = contentResolver.openInputStream(child.uri)?.use { it.readBytes() }
                if (bytes != null) {
                    out.add(
                        mapOf(
                            "relativePath" to relPath,
                            "bytes" to bytes,
                            "lastModifiedMs" to child.lastModified()
                        )
                    )
                }
            }
        }
    }

    private fun handleBackupTreeFiles(call: MethodCall, result: MethodChannel.Result) {
        val treeUriStr = call.argument<String>("treeUri") ?: ""
        val root = DocumentFile.fromTreeUri(this, Uri.parse(treeUriStr))
        if (root == null || !root.exists()) {
            result.success(null)
            return
        }

        val existing = mutableListOf<Map<String, Any>>()
        collectFilesRecursive(root, "", existing)
        if (existing.isEmpty()) {
            result.success(null)
            return
        }

        val stamp = SimpleDateFormat("yyyyMMdd'T'HHmmss'Z'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }.format(Date())

        val backupsRoot = findOrCreateDir(root, ".savesync_backups")
        val snapshotDir = findOrCreateDir(backupsRoot, "$stamp.bak")

        for (entry in existing) {
            val relPath = entry["relativePath"] as String
            val bytes = entry["bytes"] as ByteArray
            writeRelativeFile(snapshotDir, relPath, bytes)
        }
        result.success(snapshotDir.uri.toString())
    }

    private fun handleWriteTreeFiles(call: MethodCall, result: MethodChannel.Result) {
        val treeUriStr = call.argument<String>("treeUri") ?: ""
        val files = call.argument<List<Map<String, Any>>>("files") ?: emptyList()

        val root = DocumentFile.fromTreeUri(this, Uri.parse(treeUriStr))
        if (root == null || !root.exists()) {
            result.error("NOT_FOUND", "SAF tree URI is not accessible", null)
            return
        }

        for (item in files) {
            val relPath = item["relativePath"] as String
            val bytes = item["bytes"] as ByteArray
            if (relPath.contains("..") || relPath.startsWith("/")) {
                result.error("UNSAFE_PATH", "Unsafe relative path: $relPath", null)
                return
            }
            writeRelativeFile(root, relPath, bytes)
        }
        result.success(true)
    }

    private fun findOrCreateDir(parent: DocumentFile, name: String): DocumentFile {
        val existing = parent.findFile(name)
        if (existing != null && existing.isDirectory) return existing
        return parent.createDirectory(name)
            ?: throw IllegalStateException("Cannot create SAF directory: $name")
    }

    private fun writeRelativeFile(root: DocumentFile, relPath: String, bytes: ByteArray) {
        val parts = relPath.split("/").filter { it.isNotEmpty() }
        var currentDir = root
        for (i in 0 until parts.size - 1) {
            currentDir = findOrCreateDir(currentDir, parts[i])
        }
        val fileName = parts.last()
        val existingFile = currentDir.findFile(fileName)
        val targetFile = if (existingFile != null && existingFile.isFile) {
            existingFile
        } else {
            currentDir.createFile("application/octet-stream", fileName)
                ?: throw IllegalStateException("Cannot create SAF file: $relPath")
        }

        contentResolver.openOutputStream(targetFile.uri, "wt")?.use { out ->
            out.write(bytes)
            out.flush()
        } ?: throw IllegalStateException("Cannot open SAF output stream for: $relPath")
    }
}
