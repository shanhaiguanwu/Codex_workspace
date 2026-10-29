using System;
using System.IO;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using FileLens;
class CacheTests {
 static BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 static object Field(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static object Call(MainWindow w,string name,params object[] args){return typeof(MainWindow).GetMethod(name,Flags).Invoke(w,args);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Pump(int ms){var t=System.Diagnostics.Stopwatch.StartNew();while(t.ElapsedMilliseconds<ms){Application.DoEvents();System.Threading.Thread.Sleep(5);}}
 static void Wait(Func<bool> ready){var t=System.Diagnostics.Stopwatch.StartNew();while(!ready()&&t.ElapsedMilliseconds<100000){Application.DoEvents();System.Threading.Thread.Sleep(10);}Check(ready(),"Cache test timed out");}
 static FileStream Lock(string path){var timer=System.Diagnostics.Stopwatch.StartNew();while(true){try{return new FileStream(path,FileMode.Open,FileAccess.ReadWrite,FileShare.None);}catch(IOException){if(timer.ElapsedMilliseconds>10000)throw;Pump(20);}}}
 static void DeleteFile(string path){var timer=System.Diagnostics.Stopwatch.StartNew();while(true){try{File.Delete(path);return;}catch(IOException){if(timer.ElapsedMilliseconds>10000)throw;Pump(20);}}}
 static MainWindow Window(PreviewCache cache){var w=new MainWindow(null,cache);w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();Application.DoEvents();return w;}
 static CachedPreview Entry(string path,string text){return new CachedPreview{Path=Path.GetFullPath(path),SavedUtc=DateTime.UtcNow.ToString("o"),Text=text,Details="cached",Stats="saved",Page=0};}
 [STAThread] static void Main(){try{Run();}catch(Exception e){Console.Error.WriteLine(e);Environment.ExitCode=1;}}
 static void Run(){
  Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Application.EnableVisualStyles();
  string temp=Path.Combine(Path.GetTempPath(),"FileLens-cache-test-"+Guid.NewGuid());Directory.CreateDirectory(temp);
  try{
   string cacheDir=Path.Combine(temp,"cache"),path=Path.Combine(temp,"占用文件.txt"),other=Path.Combine(temp,"other.txt");
   File.WriteAllText(path,"old saved content");File.WriteAllText(other,"other file");var cache=new PreviewCache(cacheDir);
   using(var w=Window(cache)){Call(w,"LoadFile",path);Check(cache.Get(path,0)!=null,"Successful text cached");w.Close();}
   Console.WriteLine("Text cache seeded");
   string saved=new PreviewCache(cacheDir).Get(path,0).SavedUtc;
   using(var locked=Lock(path))using(var w=Window(new PreviewCache(cacheDir))){
    Call(w,"LoadFile",path);Check((bool)Field(w,"showingCached"),"Persistent cache restored in a new window");
    var banner=(Label)Field(w,"cacheBanner");var preview=(RichTextBox)Field(w,"preview");var timer=(Timer)Field(w,"retryTimer");
    Check(preview.Text.Contains("old saved content"),"Cached text restored");Check(banner.Visible&&banner.Text.Contains("缓存预览")&&banner.Text.Contains("非当前内容")&&banner.Text.Contains(DateTime.Parse(saved).ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss")),"Visible saved-time and stale-content label");
    Check(timer.Interval==1000,"Production retry interval is one second");timer.Interval=30;
    Wait(delegate{return (int)Field(w,"retryAttempts")==3&&!timer.Enabled;});Pump(150);Check((int)Field(w,"retryAttempts")==3,"Exactly three retries, then stop");
    Check(cache.Get(path,0).SavedUtc==saved,"Cache fallback does not refresh its saved time");
    using(var image=new Bitmap(w.Width,w.Height)){w.DrawToBitmap(image,new Rectangle(Point.Empty,w.Size));image.Save("Assets/ui-cache-locked.png");}
    Check(preview.Text.Contains("old saved content"),"Cached content remains after retries exhausted");
    Call(w,"LoadFile",other);Pump(150);Check(!banner.Visible&&preview.Text.Contains("other file")&&!timer.Enabled,"Switch cancels old retries and clears stale label");w.Close();
   }
   using(var w=Window(cache)){
    var timer=(Timer)Field(w,"retryTimer");timer.Interval=30;
    using(var locked=Lock(path)){
     Call(w,"LoadFile",path);Wait(delegate{return (int)Field(w,"retryAttempts")>=1;});
     byte[] data=System.Text.Encoding.UTF8.GetBytes("new saved content");locked.SetLength(0);locked.Write(data,0,data.Length);locked.Flush();
    }
    Wait(delegate{return !((Label)Field(w,"cacheBanner")).Visible&&((RichTextBox)Field(w,"preview")).Text.Contains("new saved content");});
    Check(!timer.Enabled&&!(bool)Field(w,"showingCached"),"Unlock automatically restores live preview and stops retry");Check(cache.Get(path,0).Text.Contains("new saved content"),"Successful retry replaces cached content");w.Close();
   }
   Console.WriteLine("Retry exhaustion and recovery passed");
   string noCache=Path.Combine(temp,"first-open.txt");File.WriteAllText(noCache,"first open");
   using(var locked=Lock(noCache))using(var w=Window(cache)){
    ((Timer)Field(w,"retryTimer")).Interval=30;Call(w,"LoadFile",noCache);Check(!(bool)Field(w,"showingCached")&&((Label)Field(w,"cacheBanner")).Text.Contains("无可用缓存"),"First locked open has no invented preview");w.Close();Pump(150);
   }
   DeleteFile(path);using(var w=Window(cache)){Call(w,"LoadFile",path);Check(!((Timer)Field(w,"retryTimer")).Enabled&&!(bool)Field(w,"showingCached"),"Deleted file is not replaced by stale cache");w.Close();}
   Console.WriteLine("No-cache, close and missing-file passed");
   string doc=Path.Combine(temp,"正在编辑.docx");File.Copy("Assets/test-fixtures/office/layout.docx",doc);
   using(var w=Window(cache)){
    Call(w,"LoadFile",doc);Wait(delegate{return cache.Get(doc,0)!=null;});Call(w,"RequestPage",1);Wait(delegate{return cache.Get(doc,1)!=null;});w.Close();
   }
   Console.WriteLine("Office cache seeded");
   using(var locked=Lock(doc))using(var w=Window(cache)){
    Call(w,"LoadFile",doc);Check((bool)Field(w,"showingCached")&&(int)Field(w,"currentPage")==0,"Office cached first page restored");
    Check(((SelectablePictureBox)Field(w,"picture")).Image!=null,"Cached original page image available");
    Call(w,"RequestPage",1);Wait(delegate{return (bool)Field(w,"showingCached")&&(int)Field(w,"currentPage")==1;});
    Check(((Label)Field(w,"cacheBanner")).Text.Contains("缓存预览"),"Worker sharing violation restores requested cached page");
    ((Button)Field(w,"selectText")).PerformClick();Call(w,"ZoomPage",2.0,new Point(100,100));Check((double)Field(w,"pageZoom")==2,"Cached image supports original-layout zoom");
    foreach(string file in Directory.GetFiles(cacheDir,"*.json")){var entry=new JavaScriptSerializer().Deserialize<CachedPreview>(File.ReadAllText(file));if(entry.Path==doc&&entry.Page==1)File.Delete(file);}
    Call(w,"RequestPage",0);Wait(delegate{return (bool)Field(w,"showingCached")&&(int)Field(w,"currentPage")==0;});
    Call(w,"RequestPage",1);Wait(delegate{return !(bool)Field(w,"showingCached")&&((Label)Field(w,"cacheBanner")).Text.Contains("无可用缓存");});
    Check(((SelectablePictureBox)Field(w,"picture")).Image==null,"Uncached requested page never displays the previous page as its cache");
    w.Close();Pump(150);
   }
   Console.WriteLine("Cached Office navigation and zoom passed");
   var serializer=new JavaScriptSerializer{MaxJsonLength=20*1024*1024};
   foreach(string file in Directory.GetFiles(cacheDir,"*.json")){var entry=serializer.Deserialize<CachedPreview>(File.ReadAllText(file));if(entry.Path==other){entry.SavedUtc=DateTime.UtcNow.AddHours(-25).ToString("o");File.WriteAllText(file,serializer.Serialize(entry));}}
   Check(cache.Get(other,0)==null,"Expired cache rejected");
   foreach(string file in Directory.GetFiles(cacheDir,"*.json"))File.WriteAllText(file,"{bad json");Check(cache.Get(doc,0)==null,"Corrupt cache is ignored");
   var quota=new PreviewCache(Path.Combine(temp,"quota"));for(int i=0;i<19;i++){quota.Save(Entry(Path.Combine(temp,"file"+i),"entry"));System.Threading.Thread.Sleep(2);}
   Check(Directory.GetFiles(Path.Combine(temp,"quota"),"*.json").Length<=PreviewCache.MaxEntries,"Entry-count limit enforced");Check(quota.Get(Path.Combine(temp,"file18"),0)!=null&&quota.Get(Path.Combine(temp,"file0"),0)==null,"Newest entries retained");
   string blockedDir=Path.Combine(temp,"cache-is-a-file");File.WriteAllText(blockedDir,"not a directory");var blockedCache=new PreviewCache(blockedDir);blockedCache.Save(Entry(other,"ignored"));Check(blockedCache.Get(other,0)==null,"Unavailable cache storage does not break preview");
   var oversized=new PreviewCache(Path.Combine(temp,"oversized"));oversized.Save(Entry(other,new string('x',17*1024*1024)));Check(oversized.Get(other,0)==null,"Oversized entry skipped");
   var sizeCache=new PreviewCache(Path.Combine(temp,"sizes"));string payload=new string('x',5*1024*1024);for(int i=0;i<14;i++)sizeCache.Save(Entry(Path.Combine(temp,"large"+i),payload));long total=0;foreach(string file in Directory.GetFiles(Path.Combine(temp,"sizes"),"*.json"))total+=new FileInfo(file).Length;Check(total<=PreviewCache.MaxBytes,"Total-byte limit enforced");
   Console.WriteLine("PASS: persistent text/Office page cache, timestamp/stale label, retry limit, automatic recovery, source update, file switch, close cancellation, no-cache/deleted/expired/corrupt handling, cached zoom, count and byte quotas.");
  }finally{for(int attempt=0;attempt<100;attempt++){try{Directory.Delete(temp,true);break;}catch(IOException){Pump(30);}}}
 }
}
