using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using FileLens;
class ResponsiveTests {
 [StructLayout(LayoutKind.Sequential)] struct Rect {public int Left,Top,Right,Bottom;}
 [StructLayout(LayoutKind.Sequential)] struct Range {public int Min,Max;}
 [StructLayout(LayoutKind.Sequential)] struct Format {public IntPtr Hdc,Target;public Rect Area,Page;public Range Text;}
 [DllImport("user32.dll",CharSet=CharSet.Auto)] static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wParam,IntPtr lParam);
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Wait(Func<bool> ready){var clock=System.Diagnostics.Stopwatch.StartNew();while(!ready()&&clock.ElapsedMilliseconds<100000){Application.DoEvents();System.Threading.Thread.Sleep(20);}Check(ready(),"Responsive page timed out");}
 static void Capture(Form window,RichTextBox preview,string path){
  using(var image=new Bitmap(window.Width,window.Height)){
   window.DrawToBitmap(image,new Rectangle(0,0,window.Width,window.Height));
   using(var text=new Bitmap(preview.Width,preview.Height)){
    using(var graphics=Graphics.FromImage(text)){
     graphics.Clear(Color.White);int width=(int)(text.Width*1440/graphics.DpiX),height=(int)(text.Height*1440/graphics.DpiY);
     IntPtr hdc=graphics.GetHdc();IntPtr memory=Marshal.AllocHGlobal(Marshal.SizeOf(typeof(Format)));
     try{var format=new Format{Hdc=hdc,Target=hdc,Area=new Rect{Right=width,Bottom=height},Page=new Rect{Right=width,Bottom=height},Text=new Range{Min=0,Max=-1}};Marshal.StructureToPtr(format,memory,false);SendMessage(preview.Handle,0x0439,new IntPtr(1),memory);SendMessage(preview.Handle,0x0439,IntPtr.Zero,IntPtr.Zero);}
     finally{Marshal.FreeHGlobal(memory);graphics.ReleaseHdc(hdc);}
    }
    if(path.EndsWith("wide.png")){int colored=0;for(int y=0;y<text.Height;y+=3)for(int x=0;x<text.Width;x+=3){Color c=text.GetPixel(x,y);if(c.B-c.R>60 || c.R-c.G>60)colored++;}Check(colored>20,"Inline image must actually render in the default preview");}
    Point screen=preview.PointToScreen(Point.Empty);Point point=new Point(screen.X-window.Left,screen.Y-window.Top);
    using(var graphics=Graphics.FromImage(image))graphics.DrawImageUnscaled(text,point);
   }
   image.Save(path);
  }
 }
 [STAThread] static void Main(){
  Control.CheckForIllegalCrossThreadCalls = true;
  Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
  Application.EnableVisualStyles();
  using(var window=new MainWindow(null)){
   window.StartPosition=FormStartPosition.Manual;window.Location=new Point(-3000,-3000);window.Show();Application.DoEvents();
   var flags=BindingFlags.Instance|BindingFlags.NonPublic;
   var load=typeof(MainWindow).GetMethod("LoadFile",flags);
   var preview=(RichTextBox)typeof(MainWindow).GetField("preview",flags).GetValue(window);
   var picture=(PictureBox)typeof(MainWindow).GetField("picture",flags).GetValue(window);
   var copy=typeof(MainWindow).GetMethod("ContentToCopy",flags);
   var flowWidth=typeof(MainWindow).GetField("flowWidth",flags);
   load.Invoke(window,new object[]{"Assets/test-fixtures/office/responsive.docx"});
   Wait(delegate{return picture.Image!=null;});
   Check(picture.Visible&&!preview.Visible,"Original layout is default");
   ((Button)typeof(MainWindow).GetField("selectText",flags).GetValue(window)).PerformClick();
   Wait(delegate{return preview.Visible&&!picture.Visible&&preview.Text.Contains("这是默认预览中的正文");});
   Check(preview.WordWrap,"Default page must wrap without a mode switch");
   Check(preview.Rtf.Contains(@"\pict"),"Default page keeps an embedded picture");
   Check(preview.Rtf.Contains(@"\cellx"),"Default page keeps a responsive table");
   window.Height=1150;window.Width=1440;Wait(delegate{return (int)flowWidth.GetValue(window)==preview.Width;});
   string content=preview.Text;int wide=preview.GetLineFromCharIndex(preview.TextLength-1);
   Capture(window,preview,"Assets/ui-responsive-wide.png");
   window.Width=800;Wait(delegate{return (int)flowWidth.GetValue(window)==preview.Width;});
   int narrow=preview.GetLineFromCharIndex(preview.TextLength-1);
   Check(narrow>wide,"Default original-content preview reflows into more lines when narrowed");
   Check(preview.Text==content,"Reflow preserves copy content across resize");
   int start=preview.Text.IndexOf("自动换行");Check(start>=0,"Body is present");preview.Select(start,4);
   Check((string)copy.Invoke(window,null)=="自动换行","Direct selection copies from default rich preview");
   preview.Select(0,0);
   Capture(window,preview,"Assets/ui-responsive-narrow.png");
   foreach(string file in new string[]{"Assets/test-fixtures/office/workbook.xlsx","Assets/test-fixtures/office/slides.pptx","Assets/test-fixtures/ocr/中文图片.png","Assets/test-fixtures/ocr/扫描文件.pdf"}){
    load.Invoke(window,new object[]{file});
    Wait(delegate{return picture.Image!=null;});
    ((Button)typeof(MainWindow).GetField("selectText",flags).GetValue(window)).PerformClick();
    Wait(delegate{return preview.Visible&&!picture.Visible&&preview.TextLength>10;});
    Check(preview.WordWrap,"Default reflow on "+file);
    Console.WriteLine("Default responsive preview passed: "+file);
   }
   window.Close();
  }
  Console.WriteLine("Responsive checks passed: default page, inline image, table, width reflow, stable copy and direct selection. Adaptive view was explicitly selected.");
 }
}
