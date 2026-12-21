package com.nescloud.android
import android.app.*
import android.content.*
import android.graphics.Color
import android.net.Uri
import android.os.*
import android.provider.MediaStore
import android.view.*
import android.webkit.*
import android.widget.*
import org.json.JSONObject
import org.json.JSONTokener
import java.util.Locale

class MainActivity : Activity() {
 private lateinit var library: LocalLibrary
 private lateinit var web: WebView
 private lateinit var status: TextView
 private lateinit var gameTitle: TextView
 private var currentGameId:String?=null
 private var webReady=false
 private var haptics=true
 private var scale=1f
 private val prefs by lazy { getSharedPreferences("nes-cloud",MODE_PRIVATE) }
 private val purple=Color.rgb(199,91,255); private val cyan=Color.rgb(65,235,255)
 private val bg=Color.rgb(7,5,16); private val panel=Color.rgb(28,17,45)
 private val importRom=501; private val exportBackup=502; private val importBackup=503; private val shotPermission=504
 override fun onCreate(savedInstanceState:Bundle?){super.onCreate(savedInstanceState);library=LocalLibrary(this);haptics=prefs.getBoolean("haptics",true);scale=prefs.getFloat("scale",1f);window.statusBarColor=bg;window.navigationBarColor=bg;buildUi()}
 private fun dp(n:Int)=(n*resources.displayMetrics.density).toInt()
 private fun weight()=LinearLayout.LayoutParams(0,dp(40),1f).apply{setMargins(dp(2),dp(2),dp(2),dp(2))}
 private fun button(label:String,action:()->Unit)=Button(this).apply{text=label;textSize=10f;isAllCaps=false;setTextColor(cyan);setBackgroundTintList(android.content.res.ColorStateList.valueOf(panel));stateListAnimator=null;setOnClickListener{vibrate();action()}}
 private fun vibrate(){if(!haptics)return;try{if(Build.VERSION.SDK_INT>=31){getSystemService(VibratorManager::class.java)?.defaultVibrator?.vibrate(VibrationEffect.createOneShot(12,45))}else{ @Suppress("DEPRECATION") val oldVibrator=getSystemService(VIBRATOR_SERVICE) as? Vibrator; oldVibrator?.vibrate(12)}}catch(_:Exception){}}
 private fun buildUi(){
  val root=LinearLayout(this).apply{orientation=1;setPadding(dp(12),dp(8),dp(12),dp(8));setBackgroundColor(bg)}
  val header=LinearLayout(this).apply{gravity=Gravity.CENTER_VERTICAL}
  header.addView(TextView(this).apply{text="N E S  /  C L O U D";textSize=22f;setTextColor(purple);setTypeface(null,android.graphics.Typeface.BOLD)},LinearLayout.LayoutParams(0,dp(42),1f))
  header.addView(button("⚙"){settings()},LinearLayout.LayoutParams(dp(52),dp(42)));root.addView(header)
  root.addView(TextView(this).apply{text="CYBER ARCADE  •  NEON PURPLE  •  SOMEONE COOL";textSize=9f;setTextColor(cyan);letterSpacing=.12f})
  status=TextView(this).apply{text="SYSTEM READY / IMPORT A ROM";textSize=10f;setTextColor(cyan);setPadding(dp(8),dp(8),dp(8),dp(8));setBackgroundColor(panel)};root.addView(status)
  gameTitle=TextView(this).apply{text="NO GAME SELECTED";gravity=Gravity.CENTER;textSize=11f;setTextColor(Color.WHITE);setPadding(0,dp(6),0,dp(4))};root.addView(gameTitle)
  web=WebView(this).apply{setBackgroundColor(Color.BLACK);settings.javaScriptEnabled=true;settings.domStorageEnabled=false;settings.allowFileAccess=true;settings.allowContentAccess=false;settings.mediaPlaybackRequiresUserGesture=false;webChromeClient=WebChromeClient();webViewClient=object:WebViewClient(){override fun onPageFinished(v:WebView?,u:String?){webReady=true;status.text="ENGINE ONLINE / LOCAL JSNES";currentGameId?.let{startGame(it)}}};addJavascriptInterface(Bridge(),"AndroidHost");loadUrl("file:///android_asset/emulator.html")}
  root.addView(web,LinearLayout.LayoutParams(-1,0,1f).apply{topMargin=dp(5);bottomMargin=dp(7)})
  val a=LinearLayout(this);a.addView(button("IMPORT"){chooseRom()},weight());a.addView(button("LIBRARY"){showLibrary()},weight());a.addView(button("SLOT"){chooseSlot()},weight());a.addView(button("SHOT"){screenshot()},weight());root.addView(a)
  val b=LinearLayout(this);b.addView(button("PAUSE"){js("window.pauseGame()")},weight());b.addView(button("SAVE"){save()},weight());b.addView(button("LOAD"){loadSave()},weight());b.addView(button("RESTART"){js("window.restartGame()")},weight());root.addView(b)
  root.addView(controller(),LinearLayout.LayoutParams(-1,dp((148*scale).toInt())))
  root.addView(TextView(this).apply{text="FIVE SAVE SLOTS  •  LOCAL AUTO-SAVE  •  BLUETOOTH HID";textSize=9f;setTextColor(purple);gravity=Gravity.CENTER})
  setContentView(root)
 }
 private fun controller():View{
  val row=LinearLayout(this).apply{gravity=Gravity.CENTER};val d=LinearLayout(this).apply{orientation=1;gravity=Gravity.CENTER}
  d.addView(hold("▲","UP"));val m=LinearLayout(this).apply{gravity=Gravity.CENTER};m.addView(hold("◀","LEFT"),controllerWeight());m.addView(button("✦"){},controllerWeight());m.addView(hold("▶","RIGHT"),controllerWeight());d.addView(m);d.addView(hold("▼","DOWN"));row.addView(d,LinearLayout.LayoutParams(0,-1,1f))
  val r=LinearLayout(this).apply{orientation=1;gravity=Gravity.CENTER};val s=LinearLayout(this).apply{gravity=Gravity.CENTER};s.addView(hold("SELECT","SELECT"),controllerWeight());s.addView(hold("START","START"),controllerWeight());r.addView(s);val f=LinearLayout(this).apply{gravity=Gravity.CENTER};f.addView(hold("B","B"),controllerWeight());f.addView(hold("A","A"),controllerWeight());r.addView(f);row.addView(r,LinearLayout.LayoutParams(0,-1,1f));return row
 }
 private fun controllerWeight()=LinearLayout.LayoutParams(0,dp(46),1f).apply{setMargins(dp(3),dp(3),dp(3),dp(3))}
 private fun hold(label:String,key:String)=button(label){}.apply{setOnTouchListener{v,e->when(e.action){MotionEvent.ACTION_DOWN->{press(key,true);vibrate();v.isPressed=true;true};MotionEvent.ACTION_UP,MotionEvent.ACTION_CANCEL->{press(key,false);v.isPressed=false;true};else->true}}}
 private fun js(s:String){if(webReady)web.evaluateJavascript(s,null)}
 private fun js(s:String,cb:(String)->Unit){if(webReady)web.evaluateJavascript(s,cb)}
 private fun press(k:String,down:Boolean)=js("window.pressButton("+JSONObject.quote(k)+", "+down+")")
 private fun chooseRom(){startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_MIME_TYPES,arrayOf("application/zip","application/octet-stream","application/x-nes-rom")),importRom)}
 @Deprecated("Use Activity Result API")
 override fun onActivityResult(req:Int,res:Int,data:Intent?){super.onActivityResult(req,res,data);if(res!=RESULT_OK||data?.data==null)return;val uri=data.data!!;try{when(req){importRom->{val items=contentResolver.openInputStream(uri)?.use{library.importStream(it,uri.lastPathSegment?:"game.nes")}?:error("Cannot read file");toast("Imported "+items.size+" games");showLibrary()};exportBackup->contentResolver.openOutputStream(uri)?.use{library.exportBackup(it)}?:error("Export failed");importBackup->contentResolver.openInputStream(uri)?.use{library.importBackup(it)}?:error("Import failed")}}catch(e:Exception){toast(e.message?:"File operation failed")}}
 private fun showLibrary(){
  val games=library.listGames();if(games.isEmpty()){AlertDialog.Builder(this).setTitle("Arcade vault empty").setMessage("Import .nes or ZIP files.").setPositiveButton("Import"){_,_->chooseRom()}.show();return}
  val search=EditText(this).apply{hint="Search games…";setSingleLine();setTextColor(Color.WHITE)};val filtered=games.toMutableList();val list=ListView(this)
  fun refresh(){list.adapter=ArrayAdapter(this,android.R.layout.simple_list_item_1,filtered.map{it.title+" • "+(it.bytes/1024)+" KB"})};refresh()
  val box=LinearLayout(this).apply{orientation=1;addView(search);addView(list,LinearLayout.LayoutParams(-1,dp(300)))}
  val dialog=AlertDialog.Builder(this).setTitle("YOUR GAME VAULT").setView(box).setNegativeButton("Close",null).create()
  list.setOnItemClickListener{_,_,i,_->currentGameId=filtered[i].id;gameTitle.text=filtered[i].title.uppercase(Locale.ROOT);startGame(filtered[i].id);dialog.dismiss()}
  search.addTextChangedListener(object:android.text.TextWatcher{override fun beforeTextChanged(s:CharSequence?,st:Int,c:Int,a:Int){};override fun onTextChanged(s:CharSequence?,st:Int,b:Int,c:Int){filtered.clear();filtered.addAll(games.filter{it.title.contains(s.toString(),true)});refresh()};override fun afterTextChanged(s:android.text.Editable?){}})
  dialog.show()
 }
 private fun startGame(id:String){if(!webReady){currentGameId=id;return};try{currentGameId=id;val g=library.listGames().find{it.id==id};gameTitle.text=(g?.title?:"NES GAME").uppercase(Locale.ROOT);js("window.loadGame("+JSONObject.quote(library.getRomBase64(id))+", "+JSONObject.quote(library.getSaveJson(id,prefs.getInt("slot",1)))+")"){status.text="PLAYING / "+(g?.title?:"NES GAME")}}catch(e:Exception){toast(e.message?:"Start failed")}}
 private fun save(){val id=currentGameId?:run{toast("Start a game first");return};js("window.exportSave()"){raw->try{val json=JSONTokener(raw).nextValue() as? String?:error("No save state");val slot=prefs.getInt("slot",1);library.saveState(id,slot,json);toast("Saved slot "+slot)}catch(e:Exception){toast(e.message?:"Save failed")}}}
 private fun loadSave(){val id=currentGameId?:run{toast("Start a game first");return};val slot=prefs.getInt("slot",1);val s=library.getSaveJson(id,slot);if(s.isEmpty()){toast("Slot "+slot+" is empty");return};js("window.loadState("+JSONObject.quote(s)+")");toast("Loaded slot "+slot)}
 private fun chooseSlot(){AlertDialog.Builder(this).setTitle("SELECT SAVE SLOT").setItems((1..5).map{"SAVE SLOT "+it}.toTypedArray()){_,i->prefs.edit().putInt("slot",i+1).apply();toast("Active slot "+(i+1))}.show()}
 private fun settings(){val labels=arrayOf("Haptics: "+(if(haptics)"ON" else "OFF"),"Controller size: "+(scale*100).toInt()+"%","Audio: toggle mute","Export backup to file/cloud","Import backup","Immersive fullscreen");AlertDialog.Builder(this).setTitle("NEON CONFIGURATION").setItems(labels){_,i->when(i){0->{haptics=!haptics;prefs.edit().putBoolean("haptics",haptics).apply()};1->{scale=if(scale>=1.2f)0.8f else scale+0.2f;prefs.edit().putFloat("scale",scale).apply();if(::web.isInitialized){js("window.persistNow()");web.onPause();web.removeJavascriptInterface("AndroidHost");web.destroy()};webReady=false;buildUi()};2->js("window.toggleMute()");3->startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").putExtra(Intent.EXTRA_TITLE,"NES-Cloud-backup.zip"),exportBackup);4->startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip"),importBackup);5->toggleImmersive()}}.show()}
 private fun toggleImmersive(){ @Suppress("DEPRECATION") val flags=if(window.decorView.systemUiVisibility==0) View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY else View.SYSTEM_UI_FLAG_VISIBLE; window.decorView.systemUiVisibility=flags }
 private fun screenshot(){if(Build.VERSION.SDK_INT<=28&&checkSelfPermission(android.Manifest.permission.WRITE_EXTERNAL_STORAGE)!=android.content.pm.PackageManager.PERMISSION_GRANTED){requestPermissions(arrayOf(android.Manifest.permission.WRITE_EXTERNAL_STORAGE),shotPermission);return};saveScreenshot()}
 private fun saveScreenshot(){js("window.captureFrame()"){raw->try{val encoded=JSONTokener(raw).nextValue() as? String?:error("No game frame");val bytes=android.util.Base64.decode(encoded,android.util.Base64.DEFAULT);val v=android.content.ContentValues().apply{put(MediaStore.Images.Media.DISPLAY_NAME,"NES-Cloud-"+System.currentTimeMillis()+".png");put(MediaStore.Images.Media.MIME_TYPE,"image/png");if(Build.VERSION.SDK_INT>=29)put(MediaStore.Images.Media.RELATIVE_PATH,"Pictures/NES-Cloud")};val u=contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI,v)?:error("Cannot create screenshot");contentResolver.openOutputStream(u)?.use{it.write(bytes)}?:error("Cannot save screenshot");toast("Screenshot saved")}catch(e:Exception){toast(e.message?:"Screenshot failed")}}}
 override fun onRequestPermissionsResult(r:Int,p:Array<out String>,g:IntArray){super.onRequestPermissionsResult(r,p,g);if(r==shotPermission&&g.firstOrNull()==android.content.pm.PackageManager.PERMISSION_GRANTED)saveScreenshot()}
 override fun dispatchKeyEvent(e:KeyEvent):Boolean{val k=when(e.keyCode){KeyEvent.KEYCODE_DPAD_UP->"UP";KeyEvent.KEYCODE_DPAD_DOWN->"DOWN";KeyEvent.KEYCODE_DPAD_LEFT->"LEFT";KeyEvent.KEYCODE_DPAD_RIGHT->"RIGHT";KeyEvent.KEYCODE_BUTTON_A,KeyEvent.KEYCODE_Z->"A";KeyEvent.KEYCODE_BUTTON_B,KeyEvent.KEYCODE_X->"B";KeyEvent.KEYCODE_BUTTON_START,KeyEvent.KEYCODE_ENTER->"START";KeyEvent.KEYCODE_BUTTON_SELECT->"SELECT";else->null};if(k!=null&&(e.action==KeyEvent.ACTION_DOWN||e.action==KeyEvent.ACTION_UP)){press(k,e.action==KeyEvent.ACTION_DOWN);return true};return super.dispatchKeyEvent(e)}
 inner class Bridge{@JavascriptInterface fun persistSave(j:String){currentGameId?.let{try{library.saveState(it,prefs.getInt("slot",1),j)}catch(_:Exception){}}};@JavascriptInterface fun onStarted(){runOnUiThread{status.text="PLAYING / ON-DEVICE NES ENGINE"}};@JavascriptInterface fun autoSaveEnabled()=BuildConfig.AUTO_SAVE_ENABLED;@JavascriptInterface fun autoSaveInterval()=BuildConfig.AUTO_SAVE_SECONDS;@JavascriptInterface fun onError(m:String){runOnUiThread{status.text="ENGINE ERROR / "+m}}}
 private fun toast(s:String)=Toast.makeText(this,s,Toast.LENGTH_SHORT).show()
 override fun onPause(){if(::web.isInitialized){js("window.persistNow();window.pauseForBackground()");web.onPause();if(currentGameId!=null)startPausedSessionService()};super.onPause()}
 override fun onResume(){super.onResume();if(::web.isInitialized){web.onResume();js("window.resumeFromBackground()");stopService(Intent(this,PausedGameService::class.java))}}
 private fun startPausedSessionService(){try{val i=Intent(this,PausedGameService::class.java);if(Build.VERSION.SDK_INT>=26)startForegroundService(i) else startService(i)}catch(e:Exception){status.text="GAME PAUSED / STATE SAVED"}}
 override fun onDestroy(){stopService(Intent(this,PausedGameService::class.java));if(::web.isInitialized){js("window.persistNow()");js("window.stopGame()");web.removeJavascriptInterface("AndroidHost");web.destroy()};super.onDestroy()}
}