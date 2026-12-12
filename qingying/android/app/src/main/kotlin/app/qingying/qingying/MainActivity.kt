package app.qingying.qingying

import android.app.PictureInPictureParams
import android.content.Intent
import android.content.res.Configuration
import android.provider.Settings
import android.net.wifi.WifiManager
import android.os.Build
import android.util.Rational
import android.media.AudioManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import org.json.JSONObject

class MainActivity : FlutterActivity() {
 private var platformChannel: MethodChannel? = null
 private var pendingPick: MethodChannel.Result? = null
 private var lock: WifiManager.MulticastLock? = null
 override fun configureFlutterEngine(engine: FlutterEngine) {
  super.configureFlutterEngine(engine)
  platformChannel = MethodChannel(engine.dartExecutor.binaryMessenger, "app.qingying/platform")
  platformChannel!!.setMethodCallHandler { call, result ->
   try { when(call.method) {
    "sessionRead" -> result.success(SessionVault(this).read())
    "sessionSave" -> { SessionVault(this).save(call.argument<String>("value") ?: throw IllegalArgumentException("缺少会话")); result.success(null) }
    "sessionClear" -> { SessionVault(this).clear(); result.success(null) }
    "isEmulator" -> result.success(Build.FINGERPRINT.startsWith("generic") || Build.MODEL.contains("Emulator") || Build.MODEL.contains("sdk_gphone") || Build.HARDWARE == "goldfish" || Build.HARDWARE == "ranchu" || Build.PRODUCT.startsWith("sdk"))
    "pip" -> { if(Build.VERSION.SDK_INT>=26 && packageManager.hasSystemFeature("android.software.picture_in_picture")) { if(enterPictureInPictureMode(PictureInPictureParams.Builder().setAspectRatio(Rational(16,9)).build())) result.success(null) else result.error("unavailable","系统未允许进入画中画",null) } else result.error("unavailable","当前设备不支持画中画",null) }
    "pipStatus" -> result.success(Build.VERSION.SDK_INT>=26 && isInPictureInPictureMode)
    "pickVideo" -> { if(pendingPick!=null) result.error("busy","文件选择器正在打开",null) else { pendingPick=result; startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply { type="video/*"; addCategory(Intent.CATEGORY_OPENABLE); addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION) },7201) } }
    "brightness" -> { val v=call.argument<Number>("value")?.toFloat()?:0.5f; window.attributes=window.attributes.apply { screenBrightness=v.coerceIn(0.01f,1f) }; result.success(null) }
    "brightnessReset" -> { window.attributes=window.attributes.apply { screenBrightness=-1f }; result.success(null) }
    "mediaLevels" -> { val audio=getSystemService(AUDIO_SERVICE) as AudioManager; val max=audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1); val brightness=window.attributes.screenBrightness.takeIf { it>=0 } ?: (Settings.System.getInt(contentResolver,Settings.System.SCREEN_BRIGHTNESS,128)/255f); result.success(mapOf("brightness" to brightness,"volume" to audio.getStreamVolume(AudioManager.STREAM_MUSIC).toDouble()/max)) }
    "volume" -> { val audio=getSystemService(AUDIO_SERVICE) as AudioManager; val v=(call.argument<Number>("value")?.toFloat()?:0.5f).coerceIn(0f,1f); audio.setStreamVolume(AudioManager.STREAM_MUSIC,(v*audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)).toInt(),0); result.success(null) }
    "multicast" -> { if(call.argument<Boolean>("enabled")==true) { if(lock==null) lock=(applicationContext.getSystemService(WIFI_SERVICE) as WifiManager).createMulticastLock("qingying-dlna").apply { setReferenceCounted(false) }; if(lock?.isHeld==false) lock?.acquire() } else if(lock?.isHeld==true) lock?.release(); result.success(null) }
    "downloadList" -> result.success(DownloadService.tasks(this))
    "downloadEnqueue" -> { val title=call.argument<String>("title")?:"视频"; val url=call.argument<String>("url")?:""; val headers=call.argument<Map<String,String>>("headers")?:emptyMap(); DownloadService.enqueue(this,title,url,JSONObject(headers),call.argument<String>("playlist")); result.success(null) }
    "downloadAction" -> { DownloadService.command(this,call.argument<String>("action")?:"",call.argument<String>("id")?:""); result.success(null) }
    else -> result.notImplemented()
   }} catch(e:Exception) { result.error("platform",e.message,null) }
  }
 }
 override fun onPictureInPictureModeChanged(active: Boolean, configuration: Configuration) {
  super.onPictureInPictureModeChanged(active, configuration)
  platformChannel?.invokeMethod("pipChanged", active)
 }
 override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
  super.onActivityResult(requestCode,resultCode,data)
  if(requestCode==7201) { val uri=if(resultCode==RESULT_OK)data?.data else null; if(uri!=null) { try { contentResolver.takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch(_:Exception){} };pendingPick?.success(uri?.toString());pendingPick=null }
 }
 override fun onDestroy() { if(lock?.isHeld==true)lock?.release();super.onDestroy() }
}
