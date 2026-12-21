package com.nescloud.android

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.MotionEvent
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import org.json.JSONTokener

class MainActivity : Activity() {
    private lateinit var library: LocalLibrary
    private lateinit var web: WebView
    private lateinit var status: TextView
    private var currentGameId: String? = null
    private var webReady = false
    private val importRequest = 501

    private val mint = Color.rgb(185, 244, 208)
    private val bg = Color.rgb(15, 21, 20)
    private val panel = Color.rgb(29, 39, 36)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        library = LocalLibrary(this)
        buildInterface()
    }

    private fun buildInterface() {
        val scroll = ScrollView(this).apply { setBackgroundColor(bg); isFillViewport = true }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(18), dp(16), dp(22))
            setBackgroundColor(bg)
        }
        scroll.addView(root)
        val brand = TextView(this).apply {
            text = "NES CLOUD"
            textSize = 25f
            setTextColor(mint)
            typeface = Typeface.create("sans-serif", Typeface.BOLD)
        }
        root.addView(brand)
        root.addView(TextView(this).apply {
            text = "Someone Cool  •  100% on-device emulation"
            textSize = 12f; setTextColor(Color.LTGRAY)
            setPadding(0, dp(3), 0, dp(14))
        })
        status = TextView(this).apply {
            text = "READY  ·  Import a .nes game or ZIP archive"
            textSize = 12f; setTextColor(mint); setPadding(0, dp(8), 0, dp(8))
        }
        root.addView(status)

        web = WebView(this).apply {
            setBackgroundColor(Color.BLACK)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = false
            settings.allowFileAccess = true
            settings.allowContentAccess = false
            settings.javaScriptCanOpenWindowsAutomatically = false
            settings.mediaPlaybackRequiresUserGesture = false
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    webReady = true
                    status.text = "READY  ·  Emulator loaded locally"
                    currentGameId?.let { startGame(it) }
                }
            }
            addJavascriptInterface(NativeBridge(), "AndroidHost")
            loadUrl("file:///android_asset/emulator.html")
        }
        root.addView(web, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(270)).apply {
            bottomMargin = dp(12)
        })

        val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        actions.addView(action("IMPORT ROM") { chooseRom() }, weighted())
        actions.addView(action("LIBRARY") { showLibrary() }, weighted())
        actions.addView(action("SAVE") { saveNow() }, weighted())
        root.addView(actions)

        val transport = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        transport.addView(action("PAUSE") { runJs("window.pauseGame()") }, weighted())
        transport.addView(action("LOAD SAVE") { loadSave() }, weighted())
        transport.addView(action("RESTART") { runJs("window.restartGame()") }, weighted())
        root.addView(transport.apply { setPadding(0, dp(8), 0, dp(10)) })

        val padRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        val dpad = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER }
        dpad.addView(holdButton("▲", "UP"))
        val horizontal = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        horizontal.addView(holdButton("◀", "LEFT"), weighted())
        horizontal.addView(action("●") {}, weighted())
        horizontal.addView(holdButton("▶", "RIGHT"), weighted())
        dpad.addView(horizontal)
        dpad.addView(holdButton("▼", "DOWN"))
        padRow.addView(dpad, LinearLayout.LayoutParams(0, dp(132), 1f))
        val center = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER }
        val selectStart = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        selectStart.addView(holdButton("SELECT", "SELECT"))
        selectStart.addView(holdButton("START", "START"))
        center.addView(selectStart)
        val face = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        face.addView(holdButton("B", "B"))
        face.addView(holdButton("A", "A"))
        center.addView(face)
        padRow.addView(center, LinearLayout.LayoutParams(0, dp(132), 1f))
        root.addView(padRow)

        root.addView(TextView(this).apply {
            text = "LOCAL LIBRARY  ·  LOCAL SAVE STATES  ·  NO ACCOUNT REQUIRED"
            textSize = 9f; setTextColor(Color.GRAY); gravity = Gravity.CENTER
            setPadding(0, dp(14), 0, 0)
        })
        setContentView(scroll)
    }

    private fun action(label: String, callback: () -> Unit): Button = Button(this).apply {
        text = label
        textSize = 10f
        isAllCaps = false
        setTextColor(mint)
        setBackgroundColor(panel)
        setOnClickListener { callback() }
    }

    private fun holdButton(label: String, key: String): Button = action(label) {}.apply {
        setOnTouchListener { view, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> { press(key, true); view.isPressed = true; true }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { press(key, false); view.isPressed = false; true }
                else -> true
            }
        }
    }

    private fun weighted() = LinearLayout.LayoutParams(0, dp(46), 1f).apply {
        marginStart = dp(3); marginEnd = dp(3)
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun runJs(code: String) { if (webReady) web.evaluateJavascript(code, null) }
    private fun press(key: String, down: Boolean) = runJs("window.pressButton(${JSONObject.quote(key)}, $down)")

    private fun chooseRom() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/zip", "application/octet-stream", "application/x-nes-rom"))
        }
        startActivityForResult(intent, importRequest)
    }

    @Deprecated("Use Activity Result API")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != importRequest || resultCode != RESULT_OK) return
        val uri: Uri = data?.data ?: return
        val name = uri.lastPathSegment ?: "game.nes"
        try {
            val imported = contentResolver.openInputStream(uri)?.use { library.importStream(it, name) }
                ?: throw IllegalStateException("Could not read the selected file.")
            Toast.makeText(this, "Imported ${imported.size} game(s)", Toast.LENGTH_LONG).show()
            status.text = "LIBRARY  ·  ${imported.size} game(s) imported"
            showLibrary()
        } catch (error: Exception) {
            Toast.makeText(this, error.message ?: "Import failed", Toast.LENGTH_LONG).show()
        }
    }

    private fun showLibrary() {
        val games = library.listGames()
        if (games.isEmpty()) {
            AlertDialog.Builder(this).setTitle("Your library is empty")
                .setMessage("Import a .nes file or a ZIP archive containing .nes games.")
                .setPositiveButton("Import") { _, _ -> chooseRom() }.setNegativeButton("Close", null).show()
            return
        }
        val labels = games.map { "${it.title}  ·  ${it.bytes / 1024} KB" }.toTypedArray()
        AlertDialog.Builder(this).setTitle("Choose a game").setItems(labels) { _, which ->
            currentGameId = games[which].id
            startGame(games[which].id)
        }.setNegativeButton("Close", null).show()
    }

    private fun startGame(id: String) {
        if (!webReady) { currentGameId = id; return }
        try {
            val rom = library.getRomBase64(id)
            val save = library.getSaveJson(id)
            val script = "window.loadGame(${JSONObject.quote(rom)}, ${JSONObject.quote(save)});"
            web.evaluateJavascript(script) { result ->
                status.text = if (result == "true") "PLAYING  ·  ${library.listGames().find { it.id == id }?.title ?: "NES game"}" else "LOADING  ·  Local emulator"
            }
            currentGameId = id
        } catch (error: Exception) {
            Toast.makeText(this, error.message ?: "Could not start game", Toast.LENGTH_LONG).show()
        }
    }

    private fun saveNow() {
        if (currentGameId == null) { toast("Start a game first."); return }
        web.evaluateJavascript("window.exportSave()") { value ->
            try {
                val json = JSONTokener(value).nextValue() as? String ?: throw IllegalStateException("No active game state.")
                library.saveState(currentGameId!!, json)
                toast("Game saved on this device.")
            } catch (error: Exception) { toast(error.message ?: "Save failed.") }
        }
    }

    private fun loadSave() {
        val id = currentGameId ?: run { toast("Choose a game first."); return }
        val save = library.getSaveJson(id)
        if (save.isEmpty()) { toast("No save exists for this game yet."); return }
        web.evaluateJavascript("window.loadGame(${JSONObject.quote(library.getRomBase64(id))}, ${JSONObject.quote(save)});", null)
        toast("Save loaded.")
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_SHORT).show()

    inner class NativeBridge {
        @JavascriptInterface fun persistSave(json: String) {
            val id = currentGameId ?: return
            try { library.saveState(id, json) } catch (_: Exception) { }
        }
        @JavascriptInterface fun onStarted() {
            runOnUiThread { status.text = "PLAYING  ·  On-device NES emulator" }
        }
        @JavascriptInterface fun autoSaveEnabled(): Boolean = BuildConfig.AUTO_SAVE_ENABLED
        @JavascriptInterface fun autoSaveInterval(): Int = BuildConfig.AUTO_SAVE_SECONDS
        @JavascriptInterface fun onError(message: String) {
            runOnUiThread { status.text = "EMULATOR ERROR  ·  $message" }
        }
    }

    override fun onPause() {
        runJs("window.persistNow()")
        super.onPause()
        web.onPause()
    }

    override fun onResume() {
        super.onResume()
        if (::web.isInitialized) web.onResume()
    }

    override fun onDestroy() {
        if (::web.isInitialized) {
            runJs("window.stopGame()")
            web.removeJavascriptInterface("AndroidHost")
            web.destroy()
        }
        super.onDestroy()
    }
}
