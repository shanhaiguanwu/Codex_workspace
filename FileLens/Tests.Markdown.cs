using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using FileLens;
class MarkdownTests {
 // The conversion window keeps its contract on internal members, so the test reads them the same way.
 static readonly BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Static|BindingFlags.Public;
 static object Field(object target,string name){return target.GetType().GetField(name,Flags).GetValue(target);}
 static void SetField(object target,string name,object value){target.GetType().GetField(name,Flags).SetValue(target,value);}
 static object Call(object target,string name,params object[] args){return target.GetType().GetMethod(name,Flags).Invoke(target,args);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Wait(Func<bool> ready){Wait(ready,null);}
 static void Wait(Func<bool> ready,Func<string> detail){var watch=Stopwatch.StartNew();while(!ready()&&watch.ElapsedMilliseconds<60000){Application.DoEvents();Thread.Sleep(20);}Check(ready(),detail==null?"Markdown conversion timed out":detail());}
 static readonly Type Worker=typeof(MainWindow).Assembly.GetType("FileLens.LocalPreviewWorker");
 static Dictionary<string,object> ConvertPage(string file,int page,CancellationToken token){return (Dictionary<string,object>)Worker.GetMethod("ConvertPage",Flags).Invoke(null,new object[]{file,page,token});}

 // Controlled worker: this executable answers the JSON pipe instead of Python.
 static void Emit(string payload){
  // Redirected pipes have no console, so write UTF-8 bytes instead of setting a code page.
  byte[] bytes=new UTF8Encoding(false).GetBytes(payload);
  using(var output=Console.OpenStandardOutput()){output.Write(bytes,0,bytes.Length);output.Flush();}
 }

 static int WorkerMode(bool screenshot){
  var serializer=new JavaScriptSerializer();serializer.MaxJsonLength=32*1024*1024;
  if(screenshot){
   using(var bytes=new MemoryStream()){
    Console.OpenStandardInput().CopyTo(bytes);
    bytes.Position=0;
    using(var image=Image.FromStream(bytes))
     Check(image.Width==120&&image.Height==80,"The clipboard bitmap reached the screenshot worker");
   }
   Emit("{\"markdown\":\"剪贴板图片\\n\",\"markdown_complete\":true}");
   return 0;
  }
  string body;
  using(var input=new StreamReader(Console.OpenStandardInput(),new UTF8Encoding(false)))body=input.ReadToEnd();
  var request=serializer.Deserialize<Dictionary<string,object>>(body);
  string mode=Environment.GetEnvironmentVariable("FILELENS_MARKDOWN_MODE")??"ok";
  if(mode=="timeout"){Thread.Sleep(30000);return 0;}
  if(mode=="fail"){Emit(serializer.Serialize(new Dictionary<string,object>{{"error","预览处理失败，请查看具体原因。"},{"detail","RuntimeError"},{"reason","fixture"},{"winerror",0}}));return 0;}
  bool blocked=mode=="blocked";
  var result=new Dictionary<string,object>{
   {"page",request.ContainsKey("page")?request["page"]:0},{"pages",2},
   {"markdown",blocked?"半截源文":"第一章 基本关系\r\n\r\n样品编号 A\\_01，行内关系为 $x_1 = 2$。\r\n\r\n$$\r\nx_1 + x_2 = 3\r\n$$\r\n\r\n<table>\r\n  <tr><td>样品</td><td>数值</td></tr>\r\n  <tr><td>A_01</td><td></td></tr>\r\n</table>\r\n"},
   {"markdown_problems",blocked?new string[]{"表格各行的列数不一致。"}:new string[]{"公式按识别文字原样输出，请对照原图核对结构与编号。"}},
   {"markdown_blocking",blocked?new string[]{"表格各行的列数不一致。"}:new string[]{}},
   {"markdown_complete",!blocked},{"markdown_figures",0},{"markdown_tables",1},{"markdown_unclear",0}};
  Emit(serializer.Serialize(result));return 0;
 }

 static MarkdownWindow Open(string mode,string file,string suggestedName,out string temporary){
  Environment.SetEnvironmentVariable("FILELENS_MARKDOWN_MODE",mode);
  Environment.SetEnvironmentVariable("FILELENS_PYTHON",Process.GetCurrentProcess().MainModule.FileName);
  temporary=Path.Combine(Path.GetTempPath(),"FileLensMarkdown-"+Guid.NewGuid().ToString("N"));
  Directory.CreateDirectory(temporary);
  var window=new MarkdownWindow(new Bitmap(240,160),suggestedName,suggestedName.Contains(".md")?suggestedName:"源文.md",
   delegate(CancellationToken token){return Task.Run(()=>ConvertPage(file,1,token));});
  window.StartPosition=FormStartPosition.Manual;window.Location=new Point(-3000,-3000);
  window.Show();Application.DoEvents();
  var watch=Stopwatch.StartNew();
  while((bool)Call(window,"get_Busy")&&watch.ElapsedMilliseconds<30000){Application.DoEvents();Thread.Sleep(20);}
  Check(!(bool)Call(window,"get_Busy"),"Conversion did not finish for mode "+mode+": "+Call(window,"get_StatusText"));
  return window;
 }

 static string Export(MarkdownWindow window,string path){
  object[] arguments={path,null};
  Check((bool)Call(window,"SaveSource",arguments),"Export must succeed for "+path);
  return File.ReadAllText(path,new UTF8Encoding(false));
 }

 [STAThread] static int Main(string[] args){
  string temporary=null;
  try{
   Control.CheckForIllegalCrossThreadCalls=true;
   Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
   if(args.Length>0&&(Path.GetFileName(args[0])=="worker.py"||Path.GetFileName(args[0])=="markdown_preview.py"))
    return WorkerMode(args.Length>1&&args[1]=="--screenshot");
   Application.EnableVisualStyles();
   // The app resolves its worker beside the executable, so put the modules there.
   string here=Path.GetDirectoryName(Process.GetCurrentProcess().MainModule.FileName);
   foreach(string module in new string[]{"worker.py","markdown_preview.py","ocr_preview.py","reflow_preview.py","office_preview.py"}){
    string origin=Path.GetFullPath(module);
    string target=Path.Combine(here,module);
    if(File.Exists(origin)&&!String.Equals(origin,target,StringComparison.OrdinalIgnoreCase))File.Copy(origin,target,true);
   }
   string source=Path.Combine(Path.GetTempPath(),"FileLensMarkdownSource-"+Guid.NewGuid().ToString("N")+".pdf");
   File.WriteAllText(source,"%PDF-1.4 fixture");
   // The controlled worker only answers the conversion window; rendering needs the real interpreter.
   string python=Environment.GetEnvironmentVariable("FILELENS_PYTHON");
   if(String.IsNullOrEmpty(python))python=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Python","Python313","python.exe");
   Check(File.Exists(python),"A real Python interpreter is required for page rendering: "+python);
   string fixture=args.Length>0?args[0]:Path.GetFullPath("Assets/test-fixtures/two-pages.pdf");
   Check(File.Exists(fixture),"A real two-page PDF is required: "+fixture);
   // Only the conversion window uses the controlled worker; page rendering stays real.
   Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);
   try{
    Dictionary<string,object> direct=null;
    Environment.SetEnvironmentVariable("FILELENS_PYTHON",Process.GetCurrentProcess().MainModule.FileName);
    try{direct=ConvertPage(source,1,CancellationToken.None);}
    catch(Exception fault){throw new Exception("Direct worker bridge failed: "+fault);}
    Check(direct!=null&&direct.ContainsKey("markdown"),"Direct worker bridge returns a source");
    MarkdownWindow window=Open("ok",source,"图片原名.md",out temporary);
    using(window){
     string body=Convert.ToString(Call(window,"get_SourceText"));
     Check(body.Contains("A\\_01"),"Underscore is escaped in the source. Status: "+Call(window,"get_StatusText")+" Body: "+body);
     Check(body.Contains("$x_1 = 2$"),"Inline formula keeps its LaTeX delimiter");
     Check(body.Contains("\\tag")==false,"Untagged formula has no tag");
     Check(body.Contains("<table>"),"Table is HTML");
     Check(body.Contains("<td></td>"),"Empty cell is preserved");
     Check(!body.Contains("\r"),"Editor holds LF-only text");
     Check(Convert.ToString(Call(window,"get_StatusText")).Contains("公式"),"Advisory problem is reported to the reader");

     string saved=Path.Combine(temporary,"中文 源文.md");
     string exported=Export(window,saved);
     Check(exported==body.Replace("\r\n","\n"),"Exported file equals the current source");
     byte[] bytes=File.ReadAllBytes(saved);
     Check(bytes.Length>2&&!(bytes[0]==0xEF&&bytes[1]==0xBB&&bytes[2]==0xBF),"Export has no UTF-8 BOM");
     Check(!File.ReadAllText(saved).Contains("\r"),"Export uses LF endings");
     Check(typeof(MarkdownWindow).GetMethod("CopySource",Flags)!=null,"The same window offers copy for the same text");

     // Correcting the source must reach both copy and export.
     var editing=(TextBox)Field(window,"editing");
     editing.Text=body.Replace("样品","样本");
     Check(Export(window,Path.Combine(temporary,"校正.md")).Contains("样本编号"),"Edited text is exported");
     string ion="离子为 $\\mathrm{Fe}^{3+}$。";
     editing.Text=ion;
     Check(Export(window,saved)==ion,"CH-12 exports the corrected charge");
     editing.Text=ion.Replace("3+}","3+");
     Check(!((Button)Field(window,"copySource")).Enabled&&!((Button)Field(window,"exportSource")).Enabled,
       "CH-12 blocks copying and saving when a brace is missing");
     Check(window.StatusText.Contains("第 1 行")&&window.StatusText.Contains("花括号"),"CH-12 identifies the formula line");
     object[] invalidSave={saved,null};
     Check(!window.CopySource()&&!(bool)Call(window,"SaveSource",invalidSave)&&File.ReadAllText(saved)==ion,
       "CH-12 leaves the existing export and clipboard untouched");
     editing.Text=ion;
     Check(((Button)Field(window,"copySource")).Enabled&&((Button)Field(window,"exportSource")).Enabled,
       "CH-12 restores copying and saving after the brace is restored");
     using(var shot=new Bitmap(900,640)){window.DrawToBitmap(shot,new Rectangle(Point.Empty,new Size(900,640)));shot.Save("Assets/ui-markdown.png");}
    }

    // An incomplete conversion keeps an auditable source but blocks copying and export.
    using(var blocked=Open("blocked",source,"半截.md",out temporary)){
     var copy=(Button)Field(blocked,"copySource");var save=(Button)Field(blocked,"exportSource");
     Check(!copy.Enabled&&!save.Enabled,"Blocked conversion disables copying and export");
     Check(Convert.ToString(Call(blocked,"get_SourceText")).Length>0,"Blocked conversion keeps the partial source");
     Check(Convert.ToString(Call(blocked,"get_StatusText")).Contains("未完成"),"Blocked conversion explains why");
    }

    // A worker failure must keep the original image and offer a retry.
    using(var failed=Open("fail",source,"失败.md",out temporary)){
     Check(((PictureBox)Field(failed,"preview")).Image!=null,"Failed conversion keeps the original image");
     Check(Convert.ToString(Call(failed,"get_StatusText")).Contains("失败"),"Failed conversion reports the failure");
     Check(((Button)Field(failed,"retry")).Enabled,"Failed conversion allows a retry");
     Check(!((Button)Field(failed,"copySource")).Enabled,"Failed conversion cannot copy");
    }

    // The main window exposes the same entry and names the page of a multi-page PDF.
    // This part renders for real, so the ordinary worker answers here.
    Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);
    using(var main=new MainWindow(null)){
     main.StartPosition=FormStartPosition.Manual;main.Location=new Point(-3000,-3000);main.Show();Application.DoEvents();
     Call(main,"LoadFile",fixture);
     Wait(delegate{return ((PictureBox)Field(main,"picture")).Image!=null;},
      delegate{return "Main window did not render. Meta: "+((Control)Field(main,"documentMeta")).Text+" Python: "+Environment.GetEnvironmentVariable("FILELENS_PYTHON");});
     var button=(Button)Field(main,"toMarkdown");
     Check(button!=null&&button.Visible,"Reading toolbar shows the Markdown entry");
     Check(button.Enabled,"Markdown entry is available for a rendered page");
     Check(button.AccessibleName.Contains("第 1 / 2 页"),"Button hint names the concrete PDF page, was: "+button.AccessibleName);
     Check(button.Text=="转为 Markdown","Button label stays short in a narrow toolbar, was: "+button.Text);
     Check(!String.IsNullOrEmpty(Convert.ToString(Call(main,"MarkdownFileName",fixture,0))),"Default file name is produced");
     Check(Convert.ToString(Call(main,"MarkdownFileName",fixture,1)).Contains("第2页"),"Default file name carries the page number");

     Call(main,"AddClipImage",new Bitmap(120,80),"粘贴");
     Check(button.Enabled&&(string)Field(main,"currentPath")=="","The pasted bitmap has an enabled action and no file path");
     Environment.SetEnvironmentVariable("FILELENS_PYTHON",Process.GetCurrentProcess().MainModule.FileName);
     string pastedSource=null;
     using(var timer=new System.Windows.Forms.Timer{Interval=20}){
      var watch=Stopwatch.StartNew();
      timer.Tick+=delegate{
       foreach(Form form in Application.OpenForms){
        var conversion=form as MarkdownWindow;
        if(conversion==null||(conversion.Busy&&watch.ElapsedMilliseconds<10000))continue;
        pastedSource=conversion.SourceText;
        conversion.Close();
        break;
       }
      };
      timer.Start();
      button.PerformClick();
     }
     Check(pastedSource=="剪贴板图片\n","The main toolbar converts the pasted bitmap through the screenshot worker");
     Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);
     main.Close();
    }

    // The independent image preview offers the same conversion.
    using(var preview=new ImagePreviewWindow(new Bitmap(120,80),"截图文字识别")){
     var entry=(Button)Field(preview,"toMarkdown");
     Check(entry!=null&&entry.Text.Contains("Markdown"),"Image preview offers the Markdown conversion");
     Check(Convert.ToString(Field(preview,"markdownName")).EndsWith(".md"),"Image preview supplies a default name");
    }
    Console.WriteLine("PASS: Markdown window conversion, escape rules, UTF-8 without BOM and LF export, edited source round trip, blocked and failed states, main toolbar entry with page number, and preview entry.");
    return 0;
   }finally{Environment.SetEnvironmentVariable("FILELENS_PYTHON",python);}
  }catch(Exception error){Console.Error.WriteLine(error);return 1;}
  finally{
   Environment.SetEnvironmentVariable("FILELENS_MARKDOWN_MODE",null);
   if(temporary!=null)try{Directory.Delete(temporary,true);}catch(IOException){}catch(UnauthorizedAccessException){}
  }
 }
}
