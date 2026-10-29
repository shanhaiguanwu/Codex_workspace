using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using FileLens;
class WheelTests {
 static readonly BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 [DllImport("user32.dll")]static extern IntPtr SendMessage(IntPtr handle,int message,IntPtr wParam,IntPtr lParam);
 static object Get(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static void Set(MainWindow w,string name,object value){typeof(MainWindow).GetField(name,Flags).SetValue(w,value);}
 static object Call(MainWindow w,string name,params object[] args){return typeof(MainWindow).GetMethod(name,Flags).Invoke(w,args);}
 static void Check(bool value,string message){if(!value)throw new Exception(message);}
 static void Wait(Func<bool> ready){var timer=Stopwatch.StartNew();while(!ready()&&timer.ElapsedMilliseconds<15000){Application.DoEvents();Thread.Sleep(10);}Check(ready(),"Wheel preview timed out");}
 static void Pump(int ms){var timer=Stopwatch.StartNew();while(timer.ElapsedMilliseconds<ms){Application.DoEvents();Thread.Sleep(10);}}
 static int Page(MainWindow w){return (int)Get(w,"currentPage");}
 static bool Busy(MainWindow w){return (bool)Get(w,"loadingPage");}
 static Panel View(MainWindow w){return (Panel)Get(w,"pageViewport");}
 static int Bottom(MainWindow w){return Math.Max(0,View(w).DisplayRectangle.Height-View(w).ClientSize.Height);}
 static int Y(MainWindow w){return -View(w).AutoScrollPosition.Y;}
 static void NativeWheel(MainWindow w,Control target,int delta){
  Point screen=View(w).PointToScreen(new Point(40,40));
  uint packed=(uint)(ushort)screen.X|((uint)(ushort)screen.Y<<16);
  SendMessage(target.Handle,0x020A,new IntPtr(unchecked(delta<<16)),new IntPtr((long)packed));
 }
 static void Wheel(MainWindow w,int delta){NativeWheel(w,(Control)Get(w,"picture"),delta);}
 static void Width(MainWindow w){Set(w,"fitPage",false);Set(w,"fitWidth",true);Call(w,"LayoutPageImage");View(w).AutoScrollPosition=Point.Empty;Set(w,"wheelNextFlip",0L);}
 static int FakeWorker(){
  var json=new JavaScriptSerializer();json.MaxJsonLength=20*1024*1024;
  var request=json.Deserialize<Dictionary<string,object>>(Console.In.ReadToEnd());
  string path=Convert.ToString(request["path"]);int page=Convert.ToInt32(request["page"]);
  Thread.Sleep(250);
  try{using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)) {}}
  catch(IOException e){Console.Write(json.Serialize(new Dictionary<string,object>{{"error","test file locked"},{"winerror",e.HResult&0xffff}}));return 0;}
  if(Path.GetFileName(path)=="page-error.pdf"&&page>0){Console.Write("{\"error\":\"test page failure\"}");return 0;}
  var result=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Environment.GetEnvironmentVariable("FILELENS_WHEEL_FIXTURE")));
  result["page"]=page;result["page_text"]="page "+page;
  Console.Write(json.Serialize(result));return 0;
 }
 static void Exercise(MainWindow w,string source,string other,string error){
  Call(w,"LoadFile",source);Wait(()=>!Busy(w)&&(int)Get(w,"pageCount")==3);Width(w);
  var pic=(SelectablePictureBox)Get(w,"picture");var viewport=View(w);Check(Bottom(w)>100,"Test page overflows vertically");
  int lines=SystemInformation.MouseWheelScrollLines;Check(lines!=0,"Wheel scrolling must be enabled in Windows for native event tests");
  int step=lines<0?Math.Max(1,viewport.ClientSize.Height-32):lines*Math.Max(16,w.Font.Height);
  int generation=(int)Get(w,"generation");pic.SelectAllText();string selected=pic.SelectedText;
  Wheel(w,-120);Check(Y(w)==Math.Min(Bottom(w),step)&&Page(w)==0&&(int)Get(w,"generation")==generation,"Picture wheel scrolls exactly once and does not turn early");
  viewport.AutoScrollPosition=Point.Empty;int old=Y(w);NativeWheel(w,viewport,-120);Check(Y(w)==Math.Min(Bottom(w),old+step),"Viewport background wheel scrolls exactly once");
  viewport.AutoScrollPosition=Point.Empty;old=Y(w);NativeWheel(w,w,-120);Check(Y(w)==Math.Min(Bottom(w),old+step),"Form fallback scrolls viewport without requiring picture focus");
  viewport.AutoScrollPosition=Point.Empty;old=Y(w);NativeWheel(w,(Control)Get(w,"openDefault"),-120);Check(Y(w)==Math.Min(Bottom(w),old+step),"Wheel bubbles from sidebar button focus into hovered reading viewport");
  viewport.AutoScrollPosition=Point.Empty;old=Y(w);NativeWheel(w,(Control)Get(w,"pageNumber"),-120);Check(Y(w)==Math.Min(Bottom(w),old+step),"Wheel bubbles from page-number input into reading viewport");
  Check(pic.SelectedText==selected,"Ordinary wheel preserves text selection");
  double zoom=(double)Get(w,"pageZoom");Call(w,"ReadPageWheel",-120,Keys.Control,new Point(40,40));Check(Math.Abs((double)Get(w,"pageZoom")-Math.Max(.1,zoom*.8))<.00001&&Page(w)==0,"Ctrl+wheel zooms without paging");
  Width(w);viewport.AutoScrollPosition=new Point(0,Bottom(w)-5);Wheel(w,-120);Check(Y(w)==Bottom(w)&&!Busy(w)&&Page(w)==0,"Event reaching edge stops at bottom before paging");
  Wheel(w,-120);Check(Busy(w),"Continuing down requests next page");generation=(int)Get(w,"generation");for(int i=0;i<20;i++)Wheel(w,-120);
  Check((int)Get(w,"generation")==generation,"Loading suppresses repeated page requests");Wait(()=>!Busy(w)&&Page(w)==1);
  Check(Y(w)==0&&!pic.HasSelection&&(int)Get(w,"wheelLandingPage")==-1,"Next page lands at top and clears old selection");
  Wheel(w,-32760);Check(Y(w)==Bottom(w),"Large wheel event reaches edge without skipping a page");Wheel(w,-120);Check(!Busy(w)&&Page(w)==1,"Post-load momentum cannot immediately turn again");
  Pump(350);old=Y(w);Wheel(w,120);Check(Y(w)==Math.Max(0,old-step)&&Page(w)==1&&!Busy(w),"Upward wheel scrolls within page first");
  viewport.AutoScrollPosition=Point.Empty;Wheel(w,120);Check(Busy(w),"Up at top requests previous page");Wait(()=>!Busy(w)&&Page(w)==0);Check(Y(w)==Bottom(w),"Previous page lands at its bottom");
  Set(w,"wheelNextFlip",0L);viewport.AutoScrollPosition=Point.Empty;generation=(int)Get(w,"generation");Wheel(w,120);Check(!Busy(w)&&(int)Get(w,"generation")==generation&&Page(w)==0,"First page never goes negative");
  Call(w,"ZoomPage",2.0,new Point(40,40));viewport.AutoScrollPosition=new Point(30,0);old=-viewport.AutoScrollPosition.X;Call(w,"ReadPageWheel",-120,Keys.Shift,new Point(40,40));
  Check(-viewport.AutoScrollPosition.X>old&&Page(w)==0&&!Busy(w),"Shift+wheel scrolls horizontally without paging");
  Set(w,"pageCount",1);viewport.AutoScrollPosition=new Point(0,Bottom(w));generation=(int)Get(w,"generation");Wheel(w,-120);Check((int)Get(w,"generation")==generation&&!Busy(w),"Single-page image only scrolls");Set(w,"pageCount",3);
  viewport.Visible=false;Call(w,"ReadPageWheel",-120,Keys.None,Point.Empty);Check((int)Get(w,"generation")==generation,"Text view does not receive original-layout paging");viewport.Visible=true;
  Call(w,"RequestPage",2);Wait(()=>!Busy(w)&&Page(w)==2);Width(w);viewport.AutoScrollPosition=new Point(0,Bottom(w));generation=(int)Get(w,"generation");Wheel(w,-120);Check(!Busy(w)&&(int)Get(w,"generation")==generation,"Last page never wraps");
  viewport.AutoScrollPosition=Point.Empty;for(int i=0;i<3;i++)Wheel(w,30);Check(!Busy(w),"High-resolution wheel accumulates sub-notch input");Wheel(w,30);Check(Busy(w),"Accumulated notch requests a page");Wait(()=>!Busy(w)&&Page(w)==1);Check(Y(w)==Bottom(w),"High-resolution backward paging lands at bottom");
  Set(w,"wheelNextFlip",0L);Wheel(w,-60);Check(!Busy(w),"Partial down input waits at bottom");Wheel(w,30);Check((int)Get(w,"wheelEdgeDelta")==0,"Reversing back into page clears edge accumulation");
  viewport.AutoScrollPosition=Point.Empty;Wheel(w,60);Check(!Busy(w),"Old opposite-direction delta is not reused");Wheel(w,60);Wait(()=>!Busy(w)&&Page(w)==0);
  Set(w,"wheelNextFlip",0L);Wheel(w,-120);Wait(()=>!Busy(w)&&Page(w)==1);Width(w);
  using(var locked=new FileStream(source,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){
   Wheel(w,120);Wait(()=>!Busy(w)&&(bool)Get(w,"showingCached")&&Page(w)==0);((System.Windows.Forms.Timer)Get(w,"retryTimer")).Stop();
   Check(Y(w)==Bottom(w)&&((Control)Get(w,"cacheBanner")).Visible,"Cached previous page lands at bottom after cache banner changes viewport size");
  }
  Set(w,"wheelNextFlip",0L);Wheel(w,-120);Check(Busy(w),"Paging can start from cached content");Call(w,"LoadFile",other);Wait(()=>!Busy(w)&&Page(w)==0);Pump(400);
  Check((string)Get(w,"currentPath")==other&&Page(w)==0&&Y(w)==0&&(int)Get(w,"wheelLandingPage")==-1,"Switching file cancels old wheel landing and asynchronous result");
  Call(w,"LoadFile",error);Wait(()=>!Busy(w)&&(int)Get(w,"pageCount")==3);Set(w,"wheelNextFlip",0L);Wheel(w,-120);Wait(()=>!Busy(w));
  Check(Page(w)==0&&(int)Get(w,"wheelLandingPage")==-1&&((Control)Get(w,"details")).Text.Contains("test page failure"),"Failed page clears pending landing and preserves current page");
  Set(w,"wheelNextFlip",0L);Wheel(w,-120);Check(Busy(w),"Failure does not leave paging permanently busy");w.Close();Pump(500);
 }
 static void RealPdf(string path,string cache){
  using(var w=new MainWindow(null,new PreviewCache(cache))){
   w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();Call(w,"LoadFile",Path.GetFullPath(path));Wait(()=>!Busy(w)&&(int)Get(w,"pageCount")>=2);
   var pic=(SelectablePictureBox)Get(w,"picture");if(!pic.Visible)((Button)Get(w,"selectText")).PerformClick();Check(pic.Visible,"Real PDF original layout is visible");
   Wheel(w,-120);Wait(()=>!Busy(w)&&Page(w)==1);Check(Y(w)==0&&((TextBox)Get(w,"pageNumber")).Text=="2","Real PDF wheel advances and updates page number");
   Set(w,"wheelNextFlip",0L);Wheel(w,120);Wait(()=>!Busy(w)&&Page(w)==0);Check(Y(w)==Bottom(w),"Real PDF wheel returns to previous page");w.Close();
  }
 }
 [STAThread]static int Main(string[] args){
  string temp=null,originalPython=Environment.GetEnvironmentVariable("FILELENS_PYTHON"),originalFixture=Environment.GetEnvironmentVariable("FILELENS_WHEEL_FIXTURE");
  try{
   if(args.Length==1&&Path.GetFileName(args[0])=="worker.py")return FakeWorker();
   Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Application.EnableVisualStyles();
   temp=Path.Combine(Path.GetTempPath(),"FileLensWheel-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(temp);
   string fixture=Path.Combine(temp,"page.json"),png;
   using(var image=new Bitmap(800,1400))using(var stream=new MemoryStream()){image.Save(stream,System.Drawing.Imaging.ImageFormat.Png);png=Convert.ToBase64String(stream.ToArray());}
   var result=new Dictionary<string,object>{{"preview",png},{"page",0},{"pages",3},{"page_text","page"},{"text_spans",new object[]{new Dictionary<string,object>{{"text","page"},{"before",""},{"line",0},{"box",new object[]{.1,.1,.2,.04}}}}}};
   File.WriteAllText(fixture,new JavaScriptSerializer().Serialize(result));string source=Path.Combine(temp,"source.pdf"),other=Path.Combine(temp,"other.pdf"),error=Path.Combine(temp,"page-error.pdf");
   foreach(string path in new[]{source,other,error})File.WriteAllText(path,"%PDF-1.7 test input");
   Environment.SetEnvironmentVariable("FILELENS_PYTHON",Process.GetCurrentProcess().MainModule.FileName);Environment.SetEnvironmentVariable("FILELENS_WHEEL_FIXTURE",fixture);
   using(var w=new MainWindow(null,new PreviewCache(Path.Combine(temp,"cache")))){w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();Exercise(w,source,other,error);}
   Environment.SetEnvironmentVariable("FILELENS_PYTHON",originalPython);RealPdf(args.Length>0?args[0]:"Assets/test-fixtures/two-pages.pdf",Path.Combine(temp,"real-cache"));
   Console.WriteLine("PASS: real PDF wheel paging; native picture/background/form wheel routing, scroll-before-turn, forward/backward landing, zoom, horizontal wheel, high-resolution input, loading/momentum guards, boundaries, cache, switch, error and close.");return 0;
  }catch(Exception e){Console.Error.WriteLine(e);return 1;}
  finally{Environment.SetEnvironmentVariable("FILELENS_PYTHON",originalPython);Environment.SetEnvironmentVariable("FILELENS_WHEEL_FIXTURE",originalFixture);if(temp!=null)try{Directory.Delete(temp,true);}catch(IOException){}catch(UnauthorizedAccessException){}}
 }
}
