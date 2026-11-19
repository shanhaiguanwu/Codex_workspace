using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using FileLens;
class PerformanceTests {
 static readonly BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 static object Get(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static object Call(MainWindow w,string name,params object[] args){return typeof(MainWindow).GetMethod(name,Flags).Invoke(w,args);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Wait(Func<bool> ready){var clock=Stopwatch.StartNew();while(!ready()&&clock.ElapsedMilliseconds<20000){Application.DoEvents();Thread.Sleep(10);}Check(ready(),"Performance test timed out");}
 static void Pump(int ms){var clock=Stopwatch.StartNew();while(clock.ElapsedMilliseconds<ms){Application.DoEvents();Thread.Sleep(10);}}
 static bool Ready(MainWindow w,int page){return !(bool)Get(w,"loadingPage")&&(int)Get(w,"currentPage")==page&&((PictureBox)Get(w,"picture")).Image!=null;}
 static Task Work(MainWindow w,int page){var jobs=(IDictionary)Get(w,"pageJobs");return jobs.Contains(page)?(Task)jobs[page].GetType().GetField("Work").GetValue(jobs[page]):null;}
 static void Idle(MainWindow w){Wait(()=>Get(w,"pendingPrefetch")==null||((Task)Get(w,"pendingPrefetch")).IsCompleted);}
 static int Requests(string log,string file,int page){int count=0;foreach(string path in Directory.GetFiles(log,"*.req")){try{if(File.ReadAllText(path)==Path.GetFileName(file)+"|"+page)count++;}catch(IOException){}}return count;}
 static void Place(MainWindow w){w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();}
 static void Benchmark(string path,string cache){
  using(var w=new MainWindow(null,new PreviewCache(cache))){Place(w);var clock=Stopwatch.StartNew();Call(w,"LoadFile",Path.GetFullPath(path));Wait(()=>Ready(w,0)&&(int)Get(w,"pageCount")>=2);long first=clock.ElapsedMilliseconds;
   bool optimized=typeof(MainWindow).GetField("pageJobs",Flags)!=null;if(optimized){Idle(w);Wait(()=>Work(w,1)!=null&&Work(w,1).IsCompleted);}
   clock.Restart();Call(w,"RequestPage",1);Wait(()=>Ready(w,1));long next=clock.ElapsedMilliseconds;
   clock.Restart();Call(w,"RequestPage",0);Wait(()=>Ready(w,0));long back=clock.ElapsedMilliseconds;
   Console.WriteLine((optimized?"OPTIMIZED":"BASELINE")+" first="+first+"ms next="+next+"ms back="+back+"ms");w.Close();Pump(500);
  }
 }
 static int FakeWorker(){
  var json=new JavaScriptSerializer();json.MaxJsonLength=20*1024*1024;var request=json.Deserialize<Dictionary<string,object>>(Console.In.ReadToEnd());string source=Convert.ToString(request["path"]);int page=Convert.ToInt32(request["page"]);
  File.WriteAllText(Path.Combine(Environment.GetEnvironmentVariable("FILELENS_PERF_LOG"),Guid.NewGuid().ToString("N")+".req"),Path.GetFileName(source)+"|"+page);
  string text;try{using(var stream=new FileStream(source,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))using(var reader=new StreamReader(stream)){text=reader.ReadToEnd();}}
  catch(IOException e){Console.Write(json.Serialize(new Dictionary<string,object>{{"error","test locked"},{"winerror",e.HResult&0xffff}}));return 0;}
  Thread.Sleep(650);
  if(Path.GetFileName(source)=="page-error.pdf"&&page==2){Console.Write("{\"error\":\"test page failure\"}");return 0;}
  var result=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Environment.GetEnvironmentVariable("FILELENS_PERF_FIXTURE")));result["page"]=page;result["page_text"]=text+" page "+page;Console.Write(json.Serialize(result));return 0;
 }
 static void Exercise(string temp){
  string log=Path.Combine(temp,"log");Directory.CreateDirectory(log);string fixture=Path.Combine(temp,"page.json"),png;using(var bitmap=new Bitmap(200,300))using(var stream=new MemoryStream()){bitmap.Save(stream,System.Drawing.Imaging.ImageFormat.Png);png=Convert.ToBase64String(stream.ToArray());}
  File.WriteAllText(fixture,new JavaScriptSerializer().Serialize(new Dictionary<string,object>{{"preview",png},{"page",0},{"pages",8},{"page_text","page"}}));
  Environment.SetEnvironmentVariable("FILELENS_PYTHON",Process.GetCurrentProcess().MainModule.FileName);Environment.SetEnvironmentVariable("FILELENS_PERF_LOG",log);Environment.SetEnvironmentVariable("FILELENS_PERF_FIXTURE",fixture);
  string source=Path.Combine(temp,"source.pdf"),other=Path.Combine(temp,"other.pdf"),error=Path.Combine(temp,"page-error.pdf");File.WriteAllText(source,"%PDF-1.7 revision-A");File.WriteAllText(other,"%PDF-1.7 other");File.WriteAllText(error,"%PDF-1.7 error");var cache=new PreviewCache(Path.Combine(temp,"cache"));
  using(var w=new MainWindow(null,cache)){
   Place(w);Call(w,"LoadFile",source);Wait(()=>Ready(w,0));Wait(()=>Work(w,1)!=null&&Requests(log,source,1)==1);Task pending=Work(w,1);Check(!pending.IsCompleted,"Neighbor is prefetched while UI is ready");
   Call(w,"RequestPage",1);Check(Object.ReferenceEquals(Work(w,1),pending),"Foreground joins in-flight prefetch");Wait(()=>Ready(w,1));Check(Requests(log,source,1)==1,"No duplicate worker for prefetched page");
   var clock=Stopwatch.StartNew();Call(w,"RequestPage",0);Wait(()=>Ready(w,0));Console.WriteLine("MEMORY back="+clock.ElapsedMilliseconds+"ms");Check(Requests(log,source,0)==1,"Revisit does not start another worker");
   string saved=cache.Get(source,0).SavedUtc;Pump(100);Call(w,"RequestPage",0);Wait(()=>Ready(w,0));Check(cache.Get(source,0).SavedUtc==saved,"Memory revisit preserves actual render timestamp");Idle(w);
   File.WriteAllText(source,"%PDF-1.7 revision-B");File.SetLastWriteTimeUtc(source,DateTime.UtcNow.AddSeconds(2));Call(w,"RequestPage",0);Wait(()=>Ready(w,0));Check(((string)Get(w,"pageText")).Contains("revision-B")&&Requests(log,source,0)==2,"Changed source invalidates all cached pages");Idle(w);
   using(var locked=new FileStream(source,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){
    int requests=Requests(log,source,0);Call(w,"RequestPage",0);Wait(()=>!(bool)Get(w,"loadingPage")&&(bool)Get(w,"showingCached"));((System.Windows.Forms.Timer)Get(w,"retryTimer")).Stop();Check(Requests(log,source,0)==requests+1&&((Control)Get(w,"cacheBanner")).Visible,"Exclusive lock never silently serves memory as live preview");
   }
   int before=Requests(log,source,0);Call(w,"LoadFile",source);Wait(()=>Ready(w,0));Check(Requests(log,source,0)==before+1,"Explicit reopen refreshes unchanged file");Idle(w);
   for(int page=1;page<=5;page++){Call(w,"RequestPage",page);int target=page;Wait(()=>Ready(w,target));Idle(w);Check(((IDictionary)Get(w,"pageJobs")).Count<=4,"Page cache stays bounded");}
   Check(Work(w,0)==null,"Least recently used page is evicted");before=Requests(log,source,0);Call(w,"RequestPage",0);Wait(()=>Ready(w,0));Check(Requests(log,source,0)==before+1,"Evicted page is rendered again");Idle(w);
   Call(w,"LoadFile",error);Wait(()=>Ready(w,0));Idle(w);Call(w,"RequestPage",1);Wait(()=>Ready(w,1));Idle(w);Check(Requests(log,error,2)==1,"Prefetch failure was simulated");
   Call(w,"RequestPage",2);Wait(()=>!(bool)Get(w,"loadingPage"));Check(Requests(log,error,2)==2&&(int)Get(w,"currentPage")==1,"Failed prefetch is retried and never displayed");
   Call(w,"LoadFile",source);Wait(()=>Ready(w,0));Call(w,"LoadFile",other);Wait(()=>Ready(w,0));Pump(800);Check((string)Get(w,"currentPath")==other&&((string)Get(w,"pageText")).Contains("other"),"Old prefetch cannot replace switched file");
   Call(w,"LoadFile",source);Wait(()=>Ready(w,0));var pageJobs=(IDictionary)Get(w,"pageJobs");
   w.Close();Check(!w.Visible&&!w.IsDisposed&&pageJobs.Count>0,"Closing to tray keeps page cache");
   Call(w,"ExitFromTray");Check(w.IsDisposed&&pageJobs.Count==0,"Exiting from tray releases page cache");Pump(800);
  }
  Console.WriteLine("PASS: prefetch/coalescing, worker-free revisit, render time, source invalidation, lock banner, refresh, LRU bound, failure, file switch and close.");
 }
 [STAThread]static int Main(string[] args){string temp=null,python=Environment.GetEnvironmentVariable("FILELENS_PYTHON"),fixture=Environment.GetEnvironmentVariable("FILELENS_PERF_FIXTURE"),log=Environment.GetEnvironmentVariable("FILELENS_PERF_LOG");
  try{if(args.Length==1&&Path.GetFileName(args[0])=="worker.py")return FakeWorker();Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Application.EnableVisualStyles();temp=Path.Combine(Path.GetTempPath(),"FileLensPerformance-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(temp);
   if(args.Length>0&&args[0]=="--benchmark"){Benchmark(args[1],Path.Combine(temp,"real-cache"));return 0;}
   Exercise(temp);Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);Benchmark(args.Length>0?args[0]:"Assets/test-fixtures/two-pages.pdf",Path.Combine(temp,"real-cache"));return 0;
  }catch(Exception e){Console.Error.WriteLine(e);return 1;}
  finally{Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);Environment.SetEnvironmentVariable("FILELENS_PERF_FIXTURE",fixture);Environment.SetEnvironmentVariable("FILELENS_PERF_LOG",log);if(temp!=null)try{Directory.Delete(temp,true);}catch(IOException){}catch(UnauthorizedAccessException){}}
 }
}
