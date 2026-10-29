using System;
using System.IO;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using FileLens;
class PreviewFixTests {
 static BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 static object Field(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static object Call(MainWindow w,string name,params object[] args){return typeof(MainWindow).GetMethod(name,Flags).Invoke(w,args);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Wait(Func<bool> ready){var t=System.Diagnostics.Stopwatch.StartNew();while(!ready()&&t.ElapsedMilliseconds<100000){Application.DoEvents();System.Threading.Thread.Sleep(20);}Check(ready(),"Preview timeout");}
 [STAThread] static void Main(){try{Run();}catch(Exception e){Console.Error.WriteLine(e);Environment.ExitCode=1;}}
 static void Run(){
  Control.CheckForIllegalCrossThreadCalls = true;
  Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
  Application.EnableVisualStyles();
  using(var window=new MainWindow(null)){
   window.StartPosition=FormStartPosition.Manual;window.Location=new Point(-3000,-3000);window.Show();Application.DoEvents();
   var picture=(SelectablePictureBox)Field(window,"picture");var viewport=(Panel)Field(window,"pageViewport");var preview=(RichTextBox)Field(window,"preview");
   string temporary=Path.Combine(Path.GetTempPath(),"FileLens-sharing-"+Guid.NewGuid());Directory.CreateDirectory(temporary);
   try {
    foreach(string source in new string[]{"Assets/test-fixtures/office/layout.docx","Assets/test-fixtures/office/workbook.xlsx"}){
     string path=Path.Combine(temporary,"编辑中-"+Path.GetFileName(source));File.Copy(source,path);
     byte[] before=File.ReadAllBytes(path);
     using(var holder=new FileStream(path,FileMode.Open,FileAccess.ReadWrite,FileShare.Read|FileShare.Delete)){
      bool oldDenied=false;try{using(var old=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){} }catch(IOException){oldDenied=true;}
      Check(oldDenied,"Fixture must reproduce old sharing failure");
      Call(window,"LoadFile",path);
      Check(!((Control)Field(window,"details")).Text.StartsWith("无法读取"),"Frontend reads a file open for editing");
      Wait(delegate{return picture.Image!=null;});
      Check(preview.TextLength>0,"Worker renders editor-open Office content");
      Check(holder.CanWrite,"Preview does not close the editor's write handle");
      Console.WriteLine("Editor-open preview passed: "+Path.GetExtension(path));
     }
     Check(Convert.ToBase64String(before)==Convert.ToBase64String(File.ReadAllBytes(path)),"Original file unchanged");
    }
    if(!viewport.Visible)((Button)Field(window,"selectText")).PerformClick();Application.DoEvents();
    Check(viewport.Visible&&picture.Visible&&!preview.Visible,"Original layout visible");
    picture.SelectAllText();string selected=picture.SelectedText;Check(selected.Length>0,"Original text selection");
    Point center=new Point(viewport.ClientSize.Width/2,viewport.ClientSize.Height/2);
    Call(window,"ZoomPage",2.0,center);Application.DoEvents();
    Check(Math.Abs(picture.Width-picture.Image.Width*2)<=1,"200 percent image geometry");
    Check(viewport.HorizontalScroll.Visible||viewport.VerticalScroll.Visible,"Large page scrollbars");
    Check(picture.SelectedText==selected,"Zoom preserves selection and copy");
    using(var capture=new Bitmap(window.Width,window.Height)){window.DrawToBitmap(capture,new Rectangle(Point.Empty,window.Size));capture.Save("Assets/ui-preview-zoom-200.png");}
    viewport.AutoScrollPosition=new Point(100,100);Application.DoEvents();
    Check(viewport.AutoScrollPosition.Y<0,"Can scroll a zoomed page");
    foreach(PageTextSpan span in picture.TextLayer){RectangleF box=picture.ScreenBox(span);Check(box.Left>=-1&&box.Right<=picture.Width+1,"Text boxes stay on zoomed image");}
    Call(window,"ZoomPage",9.0,center);Check((double)Field(window,"pageZoom")==4,"Zoom maximum");
    Call(window,"ZoomPage",.01,center);Check((double)Field(window,"pageZoom")==.1,"Zoom minimum");
    typeof(MainWindow).GetField("fitPage",Flags).SetValue(window,true);Call(window,"LayoutPageImage");Application.DoEvents();
    Check(picture.Width<=viewport.ClientSize.Width&&picture.Height<=viewport.ClientSize.Height,"Fit removes clipping after zoom");
    Check(!viewport.HorizontalScroll.Visible&&(((PageViewport)viewport).Continuous||!viewport.VerticalScroll.Visible),"Fit removes horizontal clipping while continuous document retains vertical scroll");
    using(var capture=new Bitmap(window.Width,window.Height)){window.DrawToBitmap(capture,new Rectangle(Point.Empty,window.Size));capture.Save("Assets/ui-preview-fit.png");}
    Call(window,"ZoomPage",1.5,center);((Button)Field(window,"next")).PerformClick();
    Wait(delegate{return (int)Field(window,"currentPage")==1;});
    Check((double)Field(window,"pageZoom")==1.5&&!picture.HasSelection,"Page turn preserves zoom and clears stale selection");
    typeof(MainWindow).GetField("fitPage",Flags).SetValue(window,true);Call(window,"LayoutPageImage");
    window.Width=800;Application.DoEvents();Check(picture.Width<=viewport.ClientSize.Width,"Fit follows window resize");
    ((Button)Field(window,"selectText")).PerformClick();Application.DoEvents();Check(preview.Visible&&!viewport.Visible,"Responsive view still works: page="+Field(window,"currentPage")+" original="+Field(window,"showOriginalLayout")+" text="+((string)Field(window,"pageText")).Length+" visible="+preview.Visible+" button="+((Button)Field(window,"selectText")).Enabled);
    string textPath=Path.Combine(temporary,"editing.txt");File.WriteAllText(textPath,"saved text");
    using(var holder=new FileStream(textPath,FileMode.Open,FileAccess.ReadWrite,FileShare.Read|FileShare.Delete)){
     Call(window,"LoadFile",textPath);Check(preview.Text.Contains("saved text"),"Editor-open text preview");
    }
    using(var exclusive=new FileStream(textPath,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){
     Call(window,"LoadFile",textPath);Check(((Control)Field(window,"details")).Text.Contains("独占"),"Exclusive lock explains recovery");
    }
    window.Close();
   }finally{Directory.Delete(temporary,true);}
  }
  for(int iteration=0;iteration<3;iteration++) using(var closing=new MainWindow(null)){
   closing.StartPosition=FormStartPosition.Manual;closing.Location=new Point(-3000,-3000);closing.Show();Application.DoEvents();
   var pic=(SelectablePictureBox)Field(closing,"picture");pic.Image=new Bitmap(1200,1600);
   typeof(MainWindow).GetField("showOriginalLayout",Flags).SetValue(closing,true);
   Call(closing,"ApplyPageView");Call(closing,"ZoomPage",2.0,new Point(200,200));
   Console.WriteLine("Closing zoomed window "+iteration);closing.Close();Application.DoEvents();
  }
  Console.WriteLine("PASS: editor-open DOCX/XLSX/text, unchanged sources, exclusive-lock hint, zoom bounds, scroll, fit resize, selection and view switching.");
 }
}
