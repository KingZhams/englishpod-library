package com.kingzhams.deskjournal

import android.Manifest
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.speech.tts.TextToSpeech
import android.speech.tts.Voice
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var rootContainer: FrameLayout
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var pendingPermissionRequest: PermissionRequest? = null
    private var lastBackPressedAt: Long = 0L
    private var tts: TextToSpeech? = null
    private var ttsReady: Boolean = false
    private val otaExecutor: ExecutorService = Executors.newSingleThreadExecutor()
    private val httpExecutor: ExecutorService = Executors.newCachedThreadPool()
    private val otaBusy = AtomicBoolean(false)

    companion object {
        const val APK_VERSION = "1.7.0"
        const val BUILTIN_WEB_VERSION = "1.7.0"
        const val BUILTIN_WEB_BUILD = 1700
        const val PREFS_NAME = "wuhou_ota_prefs"
        const val REPO_SLUG = "KingZhams/englishpod-library"
    }

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val callback = filePathCallback
        filePathCallback = null
        if (callback == null) return@registerForActivityResult
        val uris = WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data)
        callback.onReceiveValue(uris)
    }

    private val runtimePermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grantResults ->
        val req = pendingPermissionRequest
        pendingPermissionRequest = null
        if (req == null) return@registerForActivityResult
        val grantedResources = mutableListOf<String>()
        for (res in req.resources) {
            when (res) {
                PermissionRequest.RESOURCE_AUDIO_CAPTURE -> {
                    val ok = grantResults[Manifest.permission.RECORD_AUDIO] == true ||
                        hasPermission(Manifest.permission.RECORD_AUDIO)
                    if (ok) grantedResources.add(res)
                }
                PermissionRequest.RESOURCE_VIDEO_CAPTURE -> {
                    val ok = grantResults[Manifest.permission.CAMERA] == true ||
                        hasPermission(Manifest.permission.CAMERA)
                    if (ok) grantedResources.add(res)
                }
                else -> grantedResources.add(res)
            }
        }
        if (grantedResources.isNotEmpty()) {
            req.grant(grantedResources.toTypedArray())
        } else {
            req.deny()
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        rootContainer = FrameLayout(this).apply {
            fitsSystemWindows = true
            setBackgroundColor(Color.parseColor("#e6ded0"))
            layoutParams = ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }

        webView = WebView(this).apply {
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            )
        }
        rootContainer.addView(webView)
        setContentView(rootContainer)

        val builtinAssetHandler = WebViewAssetLoader.AssetsPathHandler(this)
        val otaAssetHandler = WebViewAssetLoader.PathHandler { path ->
            if (path == "index.html") {
                serveIndexWithOtaFallback(builtinAssetHandler)
            } else {
                builtinAssetHandler.handle(path)
            }
        }
        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", otaAssetHandler)
            .build()

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = false
            allowContentAccess = true
            setSupportZoom(false)
            builtInZoomControls = false
            displayZoomControls = false
            useWideViewPort = true
            loadWithOverviewMode = true
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
            cacheMode = WebSettings.LOAD_DEFAULT
        }

        webView.addJavascriptInterface(AndroidNativeBridge(), "AndroidNative")

        tts = TextToSpeech(this) { status ->
            ttsReady = (status == TextToSpeech.SUCCESS)
        }

        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView?,
                request: WebResourceRequest
            ): WebResourceResponse? {
                return assetLoader.shouldInterceptRequest(request.url)
            }

            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest
            ): Boolean {
                val url = request.url ?: return false
                if (url.host == "appassets.androidplatform.net") {
                    return false
                }
                val scheme = (url.scheme ?: "").lowercase()
                if (scheme == "http" || scheme == "https") {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, url))
                    } catch (_: Exception) {
                    }
                    return true
                }
                return false
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                val intent = try {
                    fileChooserParams?.createIntent() ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                    }
                } catch (_: Exception) {
                    Intent(Intent.ACTION_GET_CONTENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                    }
                }
                return try {
                    fileChooserLauncher.launch(intent)
                    true
                } catch (_: Exception) {
                    this@MainActivity.filePathCallback?.onReceiveValue(null)
                    this@MainActivity.filePathCallback = null
                    false
                }
            }

            override fun onPermissionRequest(request: PermissionRequest?) {
                if (request == null) return
                runOnUiThread {
                    val needed = mutableListOf<String>()
                    for (res in request.resources) {
                        if (res == PermissionRequest.RESOURCE_AUDIO_CAPTURE &&
                            !hasPermission(Manifest.permission.RECORD_AUDIO)
                        ) {
                            needed.add(Manifest.permission.RECORD_AUDIO)
                        }
                        if (res == PermissionRequest.RESOURCE_VIDEO_CAPTURE &&
                            !hasPermission(Manifest.permission.CAMERA)
                        ) {
                            needed.add(Manifest.permission.CAMERA)
                        }
                    }
                    if (needed.isEmpty()) {
                        request.grant(request.resources)
                    } else {
                        pendingPermissionRequest?.deny()
                        pendingPermissionRequest = request
                        runtimePermissionLauncher.launch(needed.toTypedArray())
                    }
                }
            }
        }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(
                    "(function(){try{if(typeof window.__closeActiveModalForBack==='function'){return window.__closeActiveModalForBack()?'closed':'none';}}catch(e){}return 'none';})()"
                ) { res ->
                    if (res != null && res.contains("closed")) {
                        return@evaluateJavascript
                    }
                    if (webView.canGoBack()) {
                        webView.goBack()
                        return@evaluateJavascript
                    }
                    val now = System.currentTimeMillis()
                    if (now - lastBackPressedAt < 2000L) {
                        isEnabled = false
                        onBackPressedDispatcher.onBackPressed()
                    } else {
                        lastBackPressedAt = now
                        Toast.makeText(
                            this@MainActivity,
                            "再按一次退出午后书桌",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                }
            }
        })

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState)
        } else {
            webView.loadUrl("https://appassets.androidplatform.net/assets/index.html")
        }
        webView.postDelayed({ performOtaCheck(false) }, 3500L)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    override fun onResume() {
        super.onResume()
        webView.onResume()
    }

    override fun onPause() {
        webView.onPause()
        super.onPause()
    }

    override fun onDestroy() {
        otaExecutor.shutdownNow()
        httpExecutor.shutdownNow()
        tts?.stop()
        tts?.shutdown()
        tts = null
        ttsReady = false
        pendingPermissionRequest?.deny()
        pendingPermissionRequest = null
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        webView.destroy()
        super.onDestroy()
    }

    private fun hasPermission(permission: String): Boolean {
        return ContextCompat.checkSelfPermission(this, permission) ==
            PackageManager.PERMISSION_GRANTED
    }

    private fun otaPrefs() = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    private fun otaDir(): File = File(filesDir, "web_ota").apply { if (!exists()) mkdirs() }

    private fun serveIndexWithOtaFallback(builtinHandler: WebViewAssetLoader.AssetsPathHandler): WebResourceResponse? {
        try {
            val prefs = otaPrefs()
            val activeBuild = prefs.getInt("active_build", 0)
            val activeFile = File(otaDir(), "active_index.html")
            if (activeFile.exists() && activeFile.length() > 200_000L && activeBuild > BUILTIN_WEB_BUILD) {
                val failCount = prefs.getInt("fail_count", 0)
                if (failCount >= 2) {
                    val prevFile = File(otaDir(), "prev_index.html")
                    val prevBuild = prefs.getInt("prev_build", 0)
                    if (prevFile.exists() && prevFile.length() > 200_000L && prevBuild > BUILTIN_WEB_BUILD) {
                        prevFile.copyTo(activeFile, overwrite = true)
                        prevFile.delete()
                        prefs.edit()
                            .putInt("active_build", prevBuild)
                            .putString("active_version", prefs.getString("prev_version", BUILTIN_WEB_VERSION))
                            .putInt("prev_build", 0)
                            .putInt("fail_count", 0)
                            .putBoolean("pending_boot", false)
                            .apply()
                    } else {
                        activeFile.delete()
                        prefs.edit()
                            .putInt("active_build", 0)
                            .putString("active_version", "")
                            .putInt("fail_count", 0)
                            .putBoolean("pending_boot", false)
                            .apply()
                    }
                    return builtinHandler.handle("index.html")
                }
                prefs.edit()
                    .putBoolean("pending_boot", true)
                    .putInt("fail_count", failCount + 1)
                    .apply()
                return WebResourceResponse("text/html", "UTF-8", FileInputStream(activeFile)).apply {
                    responseHeaders = mapOf("Cache-Control" to "no-store")
                }
            }
        } catch (_: Exception) {
        }
        return builtinHandler.handle("index.html")
    }

    private fun resolveLatestRef(): String {
        return try {
            val conn = (URL("https://api.github.com/repos/$REPO_SLUG/commits/main").openConnection() as HttpURLConnection).apply {
                connectTimeout = 7000
                readTimeout = 8000
                setRequestProperty("User-Agent", "WuhouDeskJournal/$APK_VERSION")
                setRequestProperty("Accept", "application/vnd.github+json")
            }
            try {
                if (conn.responseCode == 200) {
                    val raw = conn.inputStream.bufferedReader(Charsets.UTF_8).readText()
                    val sha = JSONObject(raw).optString("sha", "").trim()
                    if (sha.length >= 7) sha else "main"
                } else {
                    "main"
                }
            } finally {
                conn.disconnect()
            }
        } catch (_: Exception) {
            "main"
        }
    }

    private fun buildMirrorUrls(ref: String, relPath: String, blobSha: String = ""): List<String> {
        val ts = System.currentTimeMillis()
        val list = mutableListOf(
            "https://fastly.jsdelivr.net/gh/$REPO_SLUG@$ref/$relPath",
            "https://cdn.jsdelivr.net/gh/$REPO_SLUG@$ref/$relPath",
            "https://raw.githubusercontent.com/$REPO_SLUG/$ref/$relPath?t=$ts"
        )
        if (blobSha.length >= 20) {
            list.add("https://api.github.com/repos/$REPO_SLUG/git/blobs/$blobSha")
        } else {
            list.add("https://api.github.com/repos/$REPO_SLUG/contents/$relPath?ref=$ref")
        }
        return list
    }

    private fun downloadBytesWithFallback(urls: List<String>, connectMs: Int, readMs: Int): ByteArray {
        var lastErr: Exception? = null
        for (u in urls) {
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(u).openConnection() as HttpURLConnection).apply {
                    connectTimeout = connectMs
                    readTimeout = readMs
                    instanceFollowRedirects = true
                    setRequestProperty("User-Agent", "KJDesk/$APK_VERSION")
                    if (u.startsWith("https://api.github.com/repos/")) {
                        setRequestProperty("Accept", "application/vnd.github.raw")
                    }
                }
                if (conn.responseCode == 200) {
                    BufferedInputStream(conn.inputStream).use { input ->
                        val baos = ByteArrayOutputStream()
                        val buf = ByteArray(16384)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            baos.write(buf, 0, n)
                        }
                        return baos.toByteArray()
                    }
                } else {
                    lastErr = IllegalStateException("HTTP ${conn.responseCode}")
                }
            } catch (e: Exception) {
                lastErr = e
            } finally {
                conn?.disconnect()
            }
        }
        throw lastErr ?: IllegalStateException("下载失败")
    }

    private fun sha256Hex(bytes: ByteArray): String {
        val md = MessageDigest.getInstance("SHA-256")
        val digest = md.digest(bytes)
        val sb = StringBuilder(digest.size * 2)
        for (b in digest) {
            val v = b.toInt() and 0xFF
            if (v < 16) sb.append('0')
            sb.append(Integer.toHexString(v))
        }
        return sb.toString()
    }

    private fun emitOtaEvent(
        status: String,
        version: String = "",
        notes: String = "",
        manual: Boolean = false,
        message: String = ""
    ) {
        val payload = JSONObject().apply {
            put("status", status)
            put("version", version)
            put("notes", notes)
            put("manual", manual)
            put("message", message)
        }
        runOnUiThread {
            if (!::webView.isInitialized) return@runOnUiThread
            try {
                webView.evaluateJavascript(
                    "window.__onOtaEvent && window.__onOtaEvent(${payload});",
                    null
                )
            } catch (_: Exception) {
            }
        }
    }

    private fun performOtaCheck(manual: Boolean) {
        if (!otaBusy.compareAndSet(false, true)) {
            if (manual) emitOtaEvent("checking", manual = true)
            return
        }
        otaExecutor.execute {
            try {
                if (manual) emitOtaEvent("checking", manual = true)
                val ref = resolveLatestRef()
                val metaBytes = downloadBytesWithFallback(buildMirrorUrls(ref, "web/app-meta.json"), 8000, 12000)
                val meta = JSONObject(String(metaBytes, Charsets.UTF_8))
                val remoteBuild = meta.optInt("build", 0)
                val remoteVersion = meta.optString("version", "").trim()
                val expectedSha = meta.optString("sha256", "").trim().lowercase()
                val remoteFile = meta.optString("file", "web/app.bundle.txt").trim().ifEmpty { "web/app.bundle.txt" }
                val blobSha = meta.optString("blobSha", "").trim()
                val notes = meta.optString("notes", "").trim()

                val prefs = otaPrefs()
                val activeBuild = prefs.getInt("active_build", 0)
                val activeFile = File(otaDir(), "active_index.html")
                val effectiveBuild = if (activeFile.exists() && activeFile.length() > 200_000L && activeBuild > BUILTIN_WEB_BUILD) {
                    activeBuild
                } else {
                    BUILTIN_WEB_BUILD
                }

                if (remoteBuild <= effectiveBuild) {
                    if (manual) {
                        val curVer = if (effectiveBuild > BUILTIN_WEB_BUILD) {
                            prefs.getString("active_version", BUILTIN_WEB_VERSION) ?: BUILTIN_WEB_VERSION
                        } else {
                            BUILTIN_WEB_VERSION
                        }
                        emitOtaEvent("up_to_date", version = curVer, manual = true)
                    }
                    return@execute
                }
                if (expectedSha.length != 64 || remoteVersion.isEmpty()) {
                    throw IllegalStateException("云端版本清单校验信息无效")
                }

                emitOtaEvent("downloading", version = remoteVersion, notes = notes, manual = manual)
                val htmlBytes = downloadBytesWithFallback(buildMirrorUrls(ref, remoteFile, blobSha), 10000, 35000)
                if (htmlBytes.size < 300_000) {
                    throw IllegalStateException("更新包体积异常")
                }
                val headCheck = String(htmlBytes, 0, minOf(4096, htmlBytes.size), Charsets.UTF_8)
                val fullText = String(htmlBytes, Charsets.UTF_8)
                if (!headCheck.contains("<!DOCTYPE html>", ignoreCase = true) || (!fullText.contains("KJ Desk") && !fullText.contains("Folio Desk") && !fullText.contains("午后书桌"))) {
                    throw IllegalStateException("更新包内容校验失败")
                }
                val actualSha = sha256Hex(htmlBytes)
                if (!actualSha.equals(expectedSha, ignoreCase = true)) {
                    throw IllegalStateException("更新包 SHA-256 校验未通过")
                }

                val dir = otaDir()
                val pendingFile = File(dir, "pending_index.html")
                val prevFile = File(dir, "prev_index.html")
                FileOutputStream(pendingFile).use { it.write(htmlBytes) }
                val prevBuild = if (activeFile.exists() && activeFile.length() > 200_000L && activeBuild > BUILTIN_WEB_BUILD) {
                    activeFile.copyTo(prevFile, overwrite = true)
                    activeBuild
                } else {
                    0
                }
                val prevVersion = if (prevBuild > 0) (prefs.getString("active_version", "") ?: "") else ""
                if (activeFile.exists()) activeFile.delete()
                if (!pendingFile.renameTo(activeFile)) {
                    pendingFile.copyTo(activeFile, overwrite = true)
                    pendingFile.delete()
                }
                prefs.edit()
                    .putInt("active_build", remoteBuild)
                    .putString("active_version", remoteVersion)
                    .putInt("prev_build", prevBuild)
                    .putString("prev_version", prevVersion)
                    .putInt("fail_count", 0)
                    .putBoolean("pending_boot", false)
                    .apply()

                emitOtaEvent("ready", version = remoteVersion, notes = notes, manual = manual)
            } catch (e: Exception) {
                if (manual) {
                    emitOtaEvent("error", manual = true, message = e.message ?: "网络请求失败")
                }
            } finally {
                otaBusy.set(false)
            }
        }
    }

    inner class AndroidNativeBridge {
        @JavascriptInterface
        fun saveTextFile(filename: String, content: String) {
            val safeName = filename.replace(Regex("[^a-zA-Z0-9._-]"), "_")
                .ifBlank { "ewb-sync.json" }
            runOnUiThread {
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                        val values = ContentValues().apply {
                            put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                            put(MediaStore.Downloads.MIME_TYPE, "application/json")
                            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                        }
                        val uri = contentResolver.insert(
                            MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                            values
                        ) ?: throw IllegalStateException("MediaStore insert failed")
                        contentResolver.openOutputStream(uri)?.use { out ->
                            out.write(content.toByteArray(Charsets.UTF_8))
                        } ?: throw IllegalStateException("openOutputStream returned null")
                        Toast.makeText(
                            this@MainActivity,
                            "已保存到系统「下载」目录：$safeName",
                            Toast.LENGTH_LONG
                        ).show()
                    } else {
                        val dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
                        if (!dir.exists()) dir.mkdirs()
                        val target = File(dir, safeName)
                        target.writeText(content, Charsets.UTF_8)
                        Toast.makeText(
                            this@MainActivity,
                            "同步文件已保存：${target.absolutePath}",
                            Toast.LENGTH_LONG
                        ).show()
                    }
                } catch (e: Exception) {
                    Toast.makeText(
                        this@MainActivity,
                        "保存文件失败：${e.message}",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }

        @JavascriptInterface
        fun hasNativeHttp(): Boolean = true

        @JavascriptInterface
        fun nativeHttpPost(reqId: String, url: String, headersJson: String, body: String, timeoutMs: Int) {
            httpExecutor.execute {
                var conn: HttpURLConnection? = null
                val out = JSONObject()
                try {
                    if (!(url.startsWith("https://") || url.startsWith("http://"))) {
                        throw IllegalArgumentException("Unsupported URL scheme")
                    }
                    val safeReadTimeout = timeoutMs.coerceIn(10000, 90000)
                    conn = (URL(url).openConnection() as HttpURLConnection).apply {
                        requestMethod = "POST"
                        doOutput = true
                        connectTimeout = 15000
                        readTimeout = safeReadTimeout
                        instanceFollowRedirects = true
                        setRequestProperty("User-Agent", "KJDesk/$APK_VERSION")
                    }
                    var hasContentType = false
                    if (headersJson.isNotBlank()) {
                        val hObj = JSONObject(headersJson)
                        val keys = hObj.keys()
                        while (keys.hasNext()) {
                            val k = keys.next()
                            val v = hObj.optString(k, "")
                            if (k.equals("Content-Type", ignoreCase = true)) hasContentType = true
                            conn.setRequestProperty(k, v)
                        }
                    }
                    if (!hasContentType) {
                        conn.setRequestProperty("Content-Type", "application/json")
                    }
                    val reqBytes = body.toByteArray(Charsets.UTF_8)
                    conn.outputStream.use { os ->
                        os.write(reqBytes)
                        os.flush()
                    }
                    val code = conn.responseCode
                    val stream = if (code in 200..299) conn.inputStream else conn.errorStream
                    val respText = if (stream != null) {
                        stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                    } else {
                        ""
                    }
                    out.put("ok", code in 200..299)
                    out.put("status", code)
                    out.put("body", respText)
                    out.put("error", "")
                } catch (e: Exception) {
                    out.put("ok", false)
                    out.put("status", 0)
                    out.put("body", "")
                    out.put("error", "${e.javaClass.simpleName}: ${e.message ?: "network error"}")
                } finally {
                    conn?.disconnect()
                }
                val idLiteral = JSONObject.quote(reqId)
                val payloadLiteral = out.toString()
                runOnUiThread {
                    if (!::webView.isInitialized) return@runOnUiThread
                    try {
                        webView.evaluateJavascript(
                            "window.__onNativeHttpResp && window.__onNativeHttpResp($idLiteral, $payloadLiteral);",
                            null
                        )
                    } catch (_: Exception) {
                    }
                }
            }
        }

        @JavascriptInterface
        fun getWebVersionInfo(): String {
            val prefs = otaPrefs()
            val activeBuild = prefs.getInt("active_build", 0)
            val activeFile = File(otaDir(), "active_index.html")
            val usingOta = activeFile.exists() && activeFile.length() > 200_000L && activeBuild > BUILTIN_WEB_BUILD
            val webBuild = if (usingOta) activeBuild else BUILTIN_WEB_BUILD
            val webVer = if (usingOta) (prefs.getString("active_version", BUILTIN_WEB_VERSION) ?: BUILTIN_WEB_VERSION) else BUILTIN_WEB_VERSION
            return JSONObject().apply {
                put("apkVersion", APK_VERSION)
                put("webVersion", webVer)
                put("webBuild", webBuild)
                put("source", if (usingOta) "ota" else "builtin")
                put("otaSupported", true)
            }.toString()
        }

        @JavascriptInterface
        fun markWebBootOk() {
            try {
                otaPrefs().edit()
                    .putBoolean("pending_boot", false)
                    .putInt("fail_count", 0)
                    .apply()
            } catch (_: Exception) {
            }
        }

        @JavascriptInterface
        fun checkWebUpdate(manual: Boolean) {
            performOtaCheck(manual)
        }

        @JavascriptInterface
        fun applyWebUpdateNow() {
            runOnUiThread {
                try {
                    webView.clearCache(true)
                    webView.loadUrl("https://appassets.androidplatform.net/assets/index.html")
                } catch (_: Exception) {
                }
            }
        }

        @JavascriptInterface
        fun rollbackWebUpdate() {
            try {
                File(otaDir(), "active_index.html").delete()
                File(otaDir(), "prev_index.html").delete()
                otaPrefs().edit()
                    .putInt("active_build", 0)
                    .putString("active_version", "")
                    .putInt("prev_build", 0)
                    .putInt("fail_count", 0)
                    .putBoolean("pending_boot", false)
                    .apply()
            } catch (_: Exception) {
            }
            applyWebUpdateNow()
        }

        @JavascriptInterface
        fun hasNativeTts(): Boolean = ttsReady

        @JavascriptInterface
        fun stopTts() {
            runOnUiThread {
                try {
                    tts?.stop()
                } catch (_: Exception) {
                }
            }
        }

        @JavascriptInterface
        fun speakTts(text: String, accent: String, rate: Float) {
            val clean = text.trim()
            if (clean.isEmpty()) return
            runOnUiThread {
                val engine = tts
                if (!ttsReady || engine == null) return@runOnUiThread
                val wantGb = accent.equals("gb", ignoreCase = true)
                val targetLocale = if (wantGb) Locale.UK else Locale.US
                val targetCountry = if (wantGb) "GB" else "US"
                try {
                    val bestVoice = try {
                        engine.voices?.filter { v ->
                            val loc = v.locale
                            loc != null &&
                                loc.language.equals("en", ignoreCase = true) &&
                                loc.country.equals(targetCountry, ignoreCase = true)
                        }?.maxByOrNull { v ->
                            var score = 0
                            if (!v.isNetworkConnectionRequired) score += 20
                            if (v.quality >= Voice.QUALITY_HIGH) score += 40
                            else if (v.quality >= Voice.QUALITY_NORMAL) score += 20
                            val nm = (v.name ?: "").lowercase()
                            if (nm.contains("neural") || nm.contains("natural") || nm.contains("enhanced") || nm.contains("local")) score += 15
                            score
                        }
                    } catch (_: Exception) {
                        null
                    }
                    if (bestVoice != null) {
                        engine.voice = bestVoice
                    } else {
                        engine.language = targetLocale
                    }
                    engine.setSpeechRate(rate.coerceIn(0.5f, 1.5f))
                    engine.setPitch(1.0f)
                    engine.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "deskjournal_${System.currentTimeMillis()}")
                } catch (_: Exception) {
                }
            }
        }

        @JavascriptInterface
        fun setStatusBarDark(isDark: Boolean) {
            runOnUiThread {
                val bgColor = if (isDark) {
                    Color.parseColor("#141210")
                } else {
                    Color.parseColor("#e6ded0")
                }
                rootContainer.setBackgroundColor(bgColor)
                window.statusBarColor = bgColor
                window.navigationBarColor = bgColor
                val controller = WindowInsetsControllerCompat(window, window.decorView)
                controller.isAppearanceLightStatusBars = !isDark
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    controller.isAppearanceLightNavigationBars = !isDark
                }
            }
        }
    }
}
