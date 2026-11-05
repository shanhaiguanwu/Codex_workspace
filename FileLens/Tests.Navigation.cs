using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using FileLens;
class FeatureWindow:MainWindow {
 public FeatureWindow(PreviewCache cache):base(null,cache){}
 public bool Key(Keys key){Message message=new Message();return base.ProcessCmdKey(ref message,key);}
}
class NavigationTests {
 static readonly BindingFlags Flags=BindingFlags.Instance|BindingFlags.Static|BindingFlags.NonPublic;
 static object Get(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static void Set(MainWindow w,string name,object value){typeof(MainWindow).GetField(name,Flags).SetValue(w,value);}
 static object Call(MainWindow w,string name,params object[] args){return typeof(MainWindow).GetMethod(name,Flags).Invoke(w,args);}
 static void Check(bool value,string message){if(!value)throw new Exception(message);}
 static void Wait(Func<bool> ready){var timer=Stopwatch.StartNew();while(!ready()&&timer.ElapsedMilliseconds<90000){Application.DoEvents();Thread.Sleep(20);}Check(ready(),"Preview timed out");}
 static void Pump(){for(int i=0;i<5;i++){Application.DoEvents();Thread.Sleep(20);}}
 static object Span(string text,string before,int line,double y){return new Dictionary<string,object>{{"text",text},{"before",before},{"line",line},{"box",new object[]{.1,y,.3,.04}}};}
 static void SourceAndFileTests(FeatureWindow w,string folder){
  var openWith=(Button)Get(w,"openWith");Check(!openWith.Enabled&&openWith.AccessibleName=="打开方式…","Open With is accessible and disabled without a source");
  Call(w,"OpenSource",false,true);Check(!openWith.Enabled&&((Label)Get(w,"documentMeta")).Text.Contains("源文件不存在"),"Open With rejects an empty source before showing the system dialog");
  Directory.CreateDirectory(folder);Directory.CreateDirectory(Path.Combine(folder,"3 subfolder"));
  string a=Path.Combine(folder,"01 中文.txt"),b=Path.Combine(folder,"2 空格.txt"),c=Path.Combine(folder,"10%, file.txt");
  File.WriteAllText(a,"first Alpha alpha");File.WriteAllText(b,"second Beta beta");File.WriteAllText(c,"third");
  Call(w,"LoadFile",a);Check((string)Get(w,"currentPath")==a,"Loads first source");
  Check(openWith.Enabled,"Open With enabled for a valid Unicode source");
  Check(openWith.Bounds.Bottom<=((Button)Get(w,"locateSource")).Top&&((Button)Get(w,"locateSource")).Bottom<((Control)Get(w,"recentFiles")).Top,"Source actions and recent files do not overlap");
  Check(!((Button)Get(w,"previousFile")).Enabled&&((Button)Get(w,"nextFile")).Enabled,"First file boundary");
  Check(((List<string>)Get(w,"directoryFiles")).Count==3,"Only same-directory regular files");
  w.Key(Keys.Alt|Keys.Right);Check((string)Get(w,"currentPath")==b,"Natural numeric ordering and Alt+Right");
  w.Key(Keys.Alt|Keys.Left);Check((string)Get(w,"currentPath")==a,"Alt+Left returns to source");
  w.Key(Keys.Alt|Keys.Right);Wait(()=>!(bool)Get(w,"loadingPage"));Pump();
  Check((string)Get(w,"currentPath")==b&&((RichTextBox)Get(w,"preview")).Text.Contains("second"),"Late asynchronous results cannot overwrite switched file");
  Call(w,"NavigateFile",1);Wait(()=>!(bool)Get(w,"loadingPage"));
  Check((string)Get(w,"currentPath")==c&&!((Button)Get(w,"nextFile")).Enabled,"Last file boundary");
  Check(openWith.Enabled,"Open With stays enabled after switching files");
  Call(w,"NavigateFile",1);Check((string)Get(w,"currentPath")==c,"No wrapping at end");
  var open=(ProcessStartInfo)Call(w,"SourceAction",false);var locate=(ProcessStartInfo)Call(w,"SourceAction",true);
  Check(open.UseShellExecute&&open.FileName==c&&open.WorkingDirectory==folder,"Default app uses original absolute source");
  Check(locate.UseShellExecute&&Path.GetFileName(locate.FileName)=="explorer.exe"&&Path.IsPathRooted(locate.FileName)&&locate.Arguments=="/select,\""+c+"\"","Explorer selection quotes spaces, Unicode, comma and percent safely");
  Check(File.ReadAllText(a)=="first Alpha alpha"&&File.ReadAllText(b)=="second Beta beta","Sources unchanged");
  File.Delete(c);openWith.PerformClick();Check(!openWith.Enabled&&((Label)Get(w,"documentMeta")).Text.Contains("源文件不存在"),"Clicking Open With rechecks a deleted source");
  Call(w,"UpdateFileNavigation");Check(!((Button)Get(w,"openDefault")).Enabled&&!((Button)Get(w,"locateSource")).Enabled,"Deleted source disables shell actions");
  bool rejected=false;try{Call(w,"SourceAction",false);}catch(TargetInvocationException e){rejected=e.InnerException is IOException;}Check(rejected,"Missing source rejected without launching an application");
 }
 static void SearchTests(FeatureWindow w){
  var preview=(RichTextBox)Get(w,"preview");var input=(TextBox)Get(w,"findInput");
  Set(w,"pageCount",0);preview.Visible=true;((Control)Get(w,"pageViewport")).Visible=false;
  Call(w,"SetPreviewText","Alpha 中文 alpha 中文",false);w.Key(Keys.Control|Keys.F);Check(((Control)Get(w,"findBar")).Visible&&input.Enabled&&w.ActiveControl==input,"Ctrl+F targets enabled search input in hidden test window");
  input.Text="ALPHA";Check((bool)Call(w,"FindMatch",1)&&preview.SelectionStart==0&&preview.SelectedText=="Alpha","Case-insensitive first match");
  w.Key(Keys.F3);Check(preview.SelectionStart==9,"F3 finds next");w.Key(Keys.F3);Check(preview.SelectionStart==0,"Search wraps");w.Key(Keys.Shift|Keys.F3);Check(preview.SelectionStart==9,"Shift+F3 finds previous");
  input.Text="中文";Call(w,"FindMatch",-1);Check(preview.SelectionStart==15,"First reverse lookup starts at last match");
  Check(!preview.HideSelection,"Search remains highlighted while query box has focus");input.Focus();input.SelectAll();w.Key(Keys.Control|Keys.A);Check(preview.SelectionStart==15,"Editing shortcuts do not select preview content");
  input.Text="missing";Check(!(bool)Call(w,"FindMatch",1)&&((Label)Get(w,"findStatus")).Text.Contains("未找到"),"No-match feedback");
  input.Text=" ";Check(!(bool)Call(w,"FindMatch",1),"Empty query is rejected");
  w.Key(Keys.Escape);Check(!((Control)Get(w,"findBar")).Visible,"Escape closes find bar");
  Call(w,"SetPreviewText",new string('x',10001),false);input.Text="x";Call(w,"FindMatch",1);Check(((List<int>)Get(w,"findMatches")).Count==10000&&(bool)Get(w,"findTruncated"),"Dense matches have a bounded result list");
  Call(w,"SetPreviewText","replacement",false);input.Text="x";Check(!(bool)Call(w,"FindMatch",1),"Changed preview cannot reuse stale matches");
 }
 static void PageAndImageTests(FeatureWindow w){
  string image;using(var bitmap=new Bitmap(800,1600))using(var stream=new MemoryStream()){bitmap.Save(stream,System.Drawing.Imaging.ImageFormat.Png);image=Convert.ToBase64String(stream.ToArray());}
  var result=new Dictionary<string,object>{{"preview",image},{"page",0},{"pages",2},{"page_text","alpha beta alpha"},{"text_spans",new object[]{Span("alpha","",0,.1),Span("beta"," ",0,.1),Span("alpha","",1,.8)}}};
  Call(w,"ApplyWorkerResult",result);var pic=(SelectablePictureBox)Get(w,"picture");var input=(TextBox)Get(w,"findInput");var number=(TextBox)Get(w,"pageNumber");
  Check(number.Text=="1"&&number.Enabled,"Page number reflects current page");int generation=(int)Get(w,"generation");
  foreach(string bad in new[]{"0","3","-1","abc","2147483648"}){number.Text=bad;Check(!(bool)Call(w,"JumpToPage")&&(int)Get(w,"generation")==generation,"Invalid page rejected: "+bad);}
  number.Text="1";Check((bool)Call(w,"JumpToPage")&&(int)Get(w,"generation")==generation,"Jumping to current page avoids reload");
  var tools=(Control)Get(w,"zoomTools");Button width=null;foreach(Control child in tools.Controls)if(child.Text=="适应宽度")width=(Button)child;
  Check(width!=null,"Fit-width control exists");width.PerformClick();Pump();var viewport=(Panel)Get(w,"pageViewport");
  Check((bool)Get(w,"fitWidth")&&Math.Abs(pic.Width-viewport.ClientSize.Width)<=28&&!viewport.HorizontalScroll.Visible,"Fit width fills available width without horizontal scrollbar");
  w.Key(Keys.Control|Keys.F);input.Text="alpha";Call(w,"FindMatch",1);Check(pic.SelectedText=="alpha","Image search highlights first text span");
  Call(w,"FindMatch",1);Check(pic.SelectedText=="alpha"&&viewport.AutoScrollPosition.Y<0,"Image search scrolls lower match into view");
  input.Text="beta\r\nalpha";Call(w,"FindMatch",1);Check(pic.SelectedText=="beta\r\nalpha","Search maps spaces and line breaks to character boxes");
  w.Size=new Size(760,560);Pump();Check(Math.Abs(pic.Width-viewport.ClientSize.Width)<=28,"Fit width tracks window resize");
  foreach(Control child in tools.Controls)Check(child.Right<=tools.ClientSize.Width&&child.Bottom<=tools.ClientSize.Height,"Narrow zoom toolbar does not clip: "+child.Text);
  var navigation=(Control)Get(w,"navigation");foreach(Control child in navigation.Controls)Check(child.Right<=navigation.ClientSize.Width&&child.Bottom<=navigation.ClientSize.Height,"Narrow pager does not clip");
  var find=(Control)Get(w,"findBar");foreach(Control child in find.Controls)Check(child.Right<=find.ClientSize.Width&&child.Bottom<=find.ClientSize.Height,"Narrow search does not clip");
  Check(viewport.Height>=40,"Reading area stays usable at minimum window size");
  using(var capture=new Bitmap(w.Width,w.Height)){w.DrawToBitmap(capture,new Rectangle(Point.Empty,w.Size));capture.Save("Assets/ui-navigation-narrow.png");}
  w.Key(Keys.Control|Keys.D0);Check((bool)Get(w,"fitPage")&&!(bool)Get(w,"fitWidth"),"Fit-window shortcut clears fit-width mode");
  width.PerformClick();Call(w,"ZoomPage",1.0,new Point(20,20));Check(!(bool)Get(w,"fitWidth"),"Manual zoom exits fit-width mode");
  var oldImage=pic.Image;pic.Image=new Bitmap(800,100);oldImage.Dispose();width.PerformClick();Pump();Check(Math.Abs(pic.Width-viewport.ClientSize.Width)<=28&&!viewport.HorizontalScroll.Visible,"Short landscape fills width after portrait scrolling");
  Call(w,"ZoomPage",4.0,new Point(20,20));width.PerformClick();Pump();Check(Math.Abs(pic.Width-viewport.ClientSize.Width)<=28&&!viewport.HorizontalScroll.Visible,"Fit width removes stale horizontal scrolling");
  pic.SetTextLayer(null);input.Text="alpha";Check(!(bool)Call(w,"FindMatch",1),"Image without text has no fake matches");Check(!pic.SelectTextRange(-1,3)&&!pic.SelectTextRange(0,0),"Invalid text range is rejected");w.Key(Keys.Escape);
 }
 static void RealPdfTests(FeatureWindow w,string path){
  w.Size=new Size(1180,800);Call(w,"LoadFile",Path.GetFullPath(path));Wait(()=>!(bool)Get(w,"loadingPage")&&(int)Get(w,"pageCount")>=2);Check((int)Get(w,"currentPage")==0,"Real PDF starts on page one");
  var number=(TextBox)Get(w,"pageNumber");number.Text="2";((Button)Get(w,"jumpPage")).PerformClick();Wait(()=>!(bool)Get(w,"loadingPage")&&(int)Get(w,"currentPage")==1);
  Check(number.Text=="2"&&!((Button)Get(w,"next")).Enabled&&((Button)Get(w,"previous")).Enabled,"Jump renders actual page two and updates boundaries");
  number.Text="1";((Button)Get(w,"jumpPage")).PerformClick();Wait(()=>!(bool)Get(w,"loadingPage")&&(int)Get(w,"currentPage")==0);Check(((List<int>)Get(w,"findMatches")).Count==0,"Page changes clear prior search results");
 }
 [STAThread]static int Main(string[] args){string temp=Path.Combine(Path.GetTempPath(),"FileLensNavigation-"+Guid.NewGuid().ToString("N"));
  try {Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Application.EnableVisualStyles();Directory.CreateDirectory(temp);
   using(var w=new FeatureWindow(new PreviewCache(Path.Combine(temp,"cache")))){w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();Pump();SourceAndFileTests(w,Path.Combine(temp,"files"));
    if(args.Length==1&&args[0]=="--source-actions-only"){w.Close();Console.WriteLine("PASS: source actions, Open With states/validation, file switching and sidebar spacing.");return 0;}
    SearchTests(w);PageAndImageTests(w);RealPdfTests(w,"Assets/test-fixtures/two-pages.pdf");w.Close();}
   Console.WriteLine("PASS: file order/boundaries, async switching, source actions, page validation/jump, fit-width/resize, text/image search, shortcuts and narrow layout.");return 0;
  }catch(Exception e){Console.Error.WriteLine(e);return 1;}
  finally{try{Directory.Delete(temp,true);}catch(IOException){}catch(UnauthorizedAccessException){}}
 }
}
