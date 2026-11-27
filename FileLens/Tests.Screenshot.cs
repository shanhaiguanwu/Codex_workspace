using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Windows.Forms;
using FileLens;
class HotkeyProbe : Form {
 public int Hits;
 protected override void WndProc(ref Message m){ if(GlobalHotkey.IsHotkeyMessage(m.Msg,m.WParam,0x7E01)){Hits++;return;} base.WndProc(ref m); }
}
class ScreenshotTests {
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 static void Equal(Rectangle actual,Rectangle expected,string message){
  if(actual!=expected)throw new Exception(message+" expected "+expected+" got "+actual);
 }
 [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wparam,IntPtr lparam);
 [System.Runtime.InteropServices.DllImport("user32.dll")] static extern int GetWindowLong(IntPtr window,int index);
 static IntPtr At(int x,int y){return (IntPtr)((y<<16)|(x&0xffff));}
 static void Post(IntPtr window,int message,int wparam,IntPtr lparam){SendMessage(window,message,(IntPtr)wparam,lparam);}
 static Dictionary<string,object> InlineOcrResult(){
  return new Dictionary<string,object>{
   {"text","甲乙"},
   {"spans",new object[]{
    new Dictionary<string,object>{{"text","甲"},{"line",0},{"box",new object[]{.1,.2,.2,.3}}},
    new Dictionary<string,object>{{"text","乙"},{"line",0},{"box",new object[]{.3,.2,.2,.3}}}
   }}
  };
 }
 static void PumpUntil(Func<bool> ready){
  var time=Stopwatch.StartNew();
  while(!ready()&&time.ElapsedMilliseconds<3000){
   Application.DoEvents();
   System.Threading.Thread.Sleep(10);
  }
 }
 static void CheckInlineOcr(ScreenCaptureOverlay overlay, Button action){
  var view=(SelectablePictureBox)overlay.Controls.Find("captureText",false)[0];
  overlay.ScreenshotOcr=(image,token)=>InlineOcrResult();
  action.PerformClick();
  PumpUntil(()=>view.Visible);
  Check(view.Visible&&overlay.Visible&&overlay.OwnedForms.Length==0&&Application.OpenForms.Count==1,
        "OCR keeps the capture on screen without a second window");
  Equal(view.Bounds,overlay.CaptureRect,"recognized text stays on the frozen image");
  Check(view.Image==overlay.CaptureImage&&overlay.CaptureTextToCopy()=="甲乙","the overlay keeps the original image and can copy all text");
  var first=view.ScreenBox(view.TextLayer[0]);
  var second=view.ScreenBox(view.TextLayer[1]);
  int x=(int)Math.Ceiling(first.Left), y=(int)(first.Top+first.Height/2);
  Post(view.Handle,0x0201,1,At(x,y));
  Post(view.Handle,0x0200,1,At(x+4,y));
  Post(view.Handle,0x0202,0,At(x+4,y));
  Check(overlay.CaptureTextToCopy()=="甲","dragging within one word copies only that word");
  Post(view.Handle,0x0201,1,At(x,y));
  Post(view.Handle,0x0200,1,At((int)(second.Left+second.Width/2),y));
  Post(view.Handle,0x0202,0,At((int)(second.Left+second.Width/2),y));
  Check(view.HasSelection&&overlay.CaptureTextToCopy()=="甲乙","dragging over both words selects both inside the capture");
 }
 static Color Pixel(int x,int y){return Color.FromArgb(255,x,(y*7)%256,(x*3+y)%256);}
 // A page pattern that stays valid at any size: Pixel() spans one byte per channel.
 static Color PageColor(int x,int y){return Color.FromArgb(255,(x*3)%256,(y*7)%256,((x+y)*5)%256);}
 static Bitmap Page(int width,int height){
  var bitmap=new Bitmap(width,height,PixelFormat.Format32bppArgb);
  for(int y=0;y<height;y++)for(int x=0;x<width;x++)bitmap.SetPixel(x,y,PageColor(x,y));
  return bitmap;
 }
 static Bitmap Grid(int width,int height){
  var bitmap=new Bitmap(width,height,PixelFormat.Format32bppArgb);
  for(int y=0;y<height;y++)for(int x=0;x<width;x++)bitmap.SetPixel(x,y,Pixel(x,y));
  return bitmap;
 }
 [STAThread] static void Main(){
  try { Run(); }
  catch(Exception e){ Console.Error.WriteLine(e.GetType().FullName); Console.Error.WriteLine(e.Message); Console.Error.WriteLine(e.StackTrace); Environment.Exit(1); }
 }
 static void Run(){
  // Drag endpoints are inclusive.
  Equal(CaptureGeometry.Normalize(new Point(10,10),new Point(10,10)),new Rectangle(10,10,1,1),"single-pixel drag");
  Equal(CaptureGeometry.Normalize(new Point(10,10),new Point(20,10)),new Rectangle(10,10,11,1),"one-pixel-tall drag");
  Equal(CaptureGeometry.Normalize(new Point(30,40),new Point(10,10)),new Rectangle(10,10,21,31),"reverse drag keeps both ends");
  // Clipping against the virtual desktop, including negative origins.
  var desktop=new Rectangle(-1920,0,4480,1440);
  Equal(CaptureGeometry.Clamp(new Rectangle(-900,100,50,20),desktop),new Rectangle(-900,100,50,20),"inside desktop");
  Equal(CaptureGeometry.Clamp(new Rectangle(-100,1400,50,100),desktop),new Rectangle(-100,1400,50,40),"clipped at bottom edge");
  Equal(CaptureGeometry.Clamp(new Rectangle(-1930,100,20,10),desktop),new Rectangle(-1920,100,10,10),"clipped at the desktop left edge");
  Equal(CaptureGeometry.Clamp(new Rectangle(-5,-5,10,10),new Rectangle(0,0,100,100)),new Rectangle(0,0,5,5),"clipped at the origin");
  Equal(CaptureGeometry.Clamp(new Rectangle(5000,0,10,10),desktop),Rectangle.Empty,"no overlap");
  // Translation to bitmap coordinates.
  Equal(CaptureGeometry.ToBitmap(new Rectangle(-1920,0,100,50),desktop),new Rectangle(0,0,100,50),"left monitor maps to bitmap origin");
  Equal(CaptureGeometry.ToBitmap(new Rectangle(-100,200,30,30),desktop),new Rectangle(1820,200,30,30),"right monitor maps past the primary");
  // Virtual desktop union, order independent.
  Equal(CaptureGeometry.Union(new[]{new Rectangle(-1920,0,1920,1080),new Rectangle(0,0,2560,1440)}),new Rectangle(-1920,0,4480,1440),"union with monitor on the left");
  Equal(CaptureGeometry.Union(new[]{new Rectangle(0,0,2560,1440),new Rectangle(0,-1080,1920,1080)}),new Rectangle(0,-1080,2560,2520),"union with monitor above");
  Equal(CaptureGeometry.Union(new Rectangle[0]),Rectangle.Empty,"no monitors");
  // Cropping reads the pixels the selection covers.
  using(var shot=Grid(64,48)){
   using(var crop=CaptureGeometry.Crop(shot,new Rectangle(10,10,11,11),new Rectangle(0,0,64,48))){
    Check(crop!=null&&crop.Width==11&&crop.Height==11,"crop size");
    Check(crop.GetPixel(0,0).ToArgb()==Pixel(10,10).ToArgb(),"crop top-left pixel");
    Check(crop.GetPixel(10,10).ToArgb()==Pixel(20,20).ToArgb(),"crop bottom-right pixel");
   }
   using(var crop=CaptureGeometry.Crop(shot,new Rectangle(60,40,20,20),new Rectangle(0,0,64,48)))
    Check(crop.Width==4&&crop.Height==8,"crop clamps to the snapshot edge");
   Check(CaptureGeometry.Crop(shot,new Rectangle(100,100,5,5),new Rectangle(0,0,64,48))==null,"crop outside the snapshot");
   using(var crop=CaptureGeometry.Crop(shot,new Rectangle(40,40,30,30),new Rectangle(0,0,100,100)))
    Check(crop.Width==24&&crop.Height==8,"crop clamps a frame smaller than the desktop");
  }
  // A snapshot whose bounds start at a negative origin.
  var left=new Rectangle(-1920,0,1920,1080);
  using(var shot=Grid(200,120)){
   using(var crop=CaptureGeometry.Crop(shot,new Rectangle(-1915,5,6,6),left)){
    Check(crop.Width==6&&crop.Height==6,"negative-origin crop size");
    Check(crop.GetPixel(0,0).ToArgb()==Pixel(5,5).ToArgb(),"negative origin maps to bitmap origin");
    Check(crop.GetPixel(5,5).ToArgb()==Pixel(10,10).ToArgb(),"negative origin keeps pixel offsets");
   }
   using(var crop=CaptureGeometry.Crop(shot,new Rectangle(-1920,0,1,1),left))
    Check(crop.Width==1&&crop.Height==1&&crop.GetPixel(0,0).ToArgb()==Pixel(0,0).ToArgb(),"single pixel at the far corner");
  }
  // Overlay interaction: synthetic mouse messages drive the real window code.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   var hwnd=overlay.Handle;
   Post(hwnd,0x0201,1,At(10,10));
   Post(hwnd,0x0200,1,At(50,40));
   Post(hwnd,0x0202,0,At(50,40));
   Application.DoEvents();
   Check(overlay.Result==null&&overlay.Visible,"a drag freezes the selection instead of closing");
   Check(overlay.HasCapture,"the overlay keeps the frozen selection");
   var recognition=overlay.Controls.Find("recognizeCaptureText",false);
   Check(recognition.Length==1&&recognition[0] is Button&&recognition[0].Visible&&overlay.ClientRectangle.Contains(recognition[0].Bounds),
        "a normal capture has a reachable OCR action inside the overlay");
   Check(overlay.SaveButtonBounds.Width>0&&overlay.SaveButtonBounds.Right<=overlay.ClientSize.Width,"save button stays inside the overlay");
   Check(overlay.DoneButtonBounds.Width>0&&overlay.DoneButtonBounds.Bottom<=overlay.ClientSize.Height,"done button stays inside the overlay");
   Check(overlay.SaveButtonBounds.Top>40&&overlay.DoneButtonBounds.Top>40,"toolbar stays below the frozen selection");
   CheckInlineOcr(overlay,(Button)recognition[0]);
   Post(hwnd,0x0100,0x0D,IntPtr.Zero); // Enter finishes without saving
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result!=null,"Enter finishes the capture");
   using(overlay.Result){
    Check(overlay.Result.Width==41&&overlay.Result.Height==31,"overlay crop size");
    Check(overlay.Result.GetPixel(0,0).ToArgb()==Pixel(10,10).ToArgb(),"overlay crop top-left");
    Check(overlay.Result.GetPixel(40,30).ToArgb()==Pixel(50,40).ToArgb(),"overlay crop bottom-right");
   }
  }
  // The done button on the frozen selection behaves like Enter.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,10));
   Post(overlay.Handle,0x0200,1,At(80,60));
   Post(overlay.Handle,0x0202,0,At(80,60));
   Application.DoEvents();
   var done=overlay.DoneButtonBounds;
   Post(overlay.Handle,0x0201,1,At(done.Left+done.Width/2,done.Top+done.Height/2));
   Post(overlay.Handle,0x0202,0,At(done.Left+done.Width/2,done.Top+done.Height/2));
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result!=null,"the done button finishes the capture");
   using(overlay.Result) Check(overlay.Result.Width==71&&overlay.Result.Height==51,"done button crop size");
  }
  // The pin opens a separate topmost window that owns the frozen pixels.
  Bitmap pinnedImage;
  Point pinnedLocation;
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,10));
   Post(overlay.Handle,0x0200,1,At(140,105));
   Post(overlay.Handle,0x0202,0,At(140,105));
   var pin=(Button)overlay.Controls["pinCapture"];
   Check(pin.Visible&&pin.AccessibleName=="置顶截图"&&overlay.ClientRectangle.Contains(pin.Bounds),"ordinary captures have a reachable pin action");
   var location=overlay.PointToScreen(overlay.CaptureRect.Location);
   pin.PerformClick();
   Check(!overlay.Visible&&overlay.PinLocation==location&&overlay.Result!=null,"pin closes the overlay and transfers the capture with its position");
   pinnedImage=overlay.Result;
   pinnedLocation=overlay.PinLocation.Value;
  }
  using(var pinned=PinnedScreenshotWindow.ShowCapture(pinnedImage,pinnedLocation)){
   var picture=(SelectablePictureBox)pinned.Controls["pinnedPicture"];
   var close=(Button)pinned.Controls["closePinnedCapture"];
   var recognize=(Button)pinned.Controls["recognizePinnedText"];
   Check(pinned.Visible&&pinned.Owner==null&&(GetWindowLong(pinned.Handle,-20)&8)!=0,"the pin creates an independent native topmost window");
   Check(pinned.FormBorderStyle==FormBorderStyle.None&&pinned.Size==pinned.ClientSize&&pinned.BackColor.GetBrightness()>.8,
         "the pin has a light border without a native title bar");
   Equal(picture.Bounds,Rectangle.Inflate(pinned.ClientRectangle,-1,-1),"the pin keeps a one-pixel border around the image");
   Check(close.Visible&&close.Text=="×"&&close.Right==pinned.ClientSize.Width-1&&close.Top==1&&recognize.Right<close.Left,
         "visible recognition and close buttons stay on the top-right inside the border");
   Check(pinned.GetChildAtPoint(new Point(close.Left+4,close.Top+4))==close&&
         pinned.GetChildAtPoint(new Point(recognize.Left+4,recognize.Top+4))==recognize,
         "the picture does not cover the two actions");
   Check(close.ForeColor.GetBrightness()>.9&&recognize.ForeColor.GetBrightness()>.9&&
         picture.ContextMenuStrip==null&&pinned.ContextMenuStrip==null,"actions use light text without a context menu");
   Check(picture.Image==pinnedImage&&pinnedImage.GetPixel(0,0).ToArgb()==Pixel(10,10).ToArgb(),"the pinned window shows the original screenshot after the overlay is disposed");
   Point beforeMove=pinned.Location;
   Post(picture.Handle,0x0201,1,At(10,10));
   Post(picture.Handle,0x0200,1,At(25,20));
   Post(picture.Handle,0x0202,0,At(10,10));
   Check(pinned.Location==new Point(beforeMove.X+15,beforeMove.Y+10),"left drag moves the borderless pin before recognition");
   pinned.ScreenshotOcr=(image,token)=>InlineOcrResult();
   recognize.PerformClick();
   PumpUntil(()=>picture.TextLayer.Count!=0);
   Check(picture.TextLayer.Count==2&&pinned.TextToCopy()=="甲乙","OCR runs in place from the visible recognition button");
   var word=picture.ScreenBox(picture.TextLayer[0]);
   int x=(int)Math.Ceiling(word.Left), y=(int)(word.Top+word.Height/2);
   Post(picture.Handle,0x0201,1,At(x,y));
   Post(picture.Handle,0x0200,1,At(x+5,y));
   Post(picture.Handle,0x0202,0,At(x+5,y));
   Check(pinned.TextToCopy()=="甲","dragging after recognition selects text in the pin");
   beforeMove=pinned.Location;
   Post(picture.Handle,0x0207,16,At(10,10));
   Post(picture.Handle,0x0200,16,At(19,23));
   Post(picture.Handle,0x0208,0,At(10,10));
   Check(pinned.Location==new Point(beforeMove.X+9,beforeMove.Y+13)&&pinned.TextToCopy()=="甲","middle drag moves the pin without losing the selection");
   int beforeZoom=pinned.Width;
   Point wheelPoint=picture.PointToScreen(new Point(20,40));
   Post(picture.Handle,0x020A,120<<16,At(wheelPoint.X,wheelPoint.Y));
   Check(pinned.Width>beforeZoom&&close.Right==pinned.ClientSize.Width-1,"the controls follow the top-right corner while zooming");
   close.PerformClick();
   Check(pinned.IsDisposed&&picture.Image==null,"the close button closes the pin and releases its image");
  }
  // The bar's right edge follows the right edge of a wide selection.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(60,10));
   Post(overlay.Handle,0x0200,1,At(190,40));
   Post(overlay.Handle,0x0202,0,At(190,40));
   Application.DoEvents();
   Check(overlay.HasCapture,"wide drag freezes a selection");
   Check(overlay.DoneButtonBounds.Right+4==191,"toolbar is right-aligned to the selection");
  }
  // Near the bottom edge the toolbar flips above the selection instead of covering it.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,90));
   Post(overlay.Handle,0x0200,1,At(60,120));
   Post(overlay.Handle,0x0202,0,At(60,120));
   Application.DoEvents();
   Check(overlay.HasCapture,"bottom drag freezes a selection");
   Check(overlay.SaveButtonBounds.Bottom<=90&&overlay.DoneButtonBounds.Bottom<=90,"toolbar flips above the selection");
  }
  // A shorter monitor ends before the virtual desktop does.
  var unevenDesktop=new Rectangle(-120,0,240,180);
  var unevenMonitors=new[]{new Rectangle(-120,0,120,100),new Rectangle(0,0,120,180)};
  using(var overlay=new ScreenCaptureOverlay(Grid(240,180),unevenDesktop,unevenMonitors)){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(20,56));
   Post(overlay.Handle,0x0202,0,At(110,95));
   Application.DoEvents();
   var shorterMonitor=new Rectangle(0,0,120,100);
   Check(overlay.HasCapture&&shorterMonitor.Contains(overlay.SaveButtonBounds)&&shorterMonitor.Contains(overlay.DoneButtonBounds),"toolbar stays on the shorter monitor");
   Check(overlay.DoneButtonBounds.Bottom<56,"toolbar flips at the physical monitor edge");
   Post(overlay.Handle,0x0201,1,At(180,40));
   Post(overlay.Handle,0x0202,0,At(90,50));
   Application.DoEvents();
   Check(overlay.HasCapture&&shorterMonitor.Contains(overlay.SaveButtonBounds)&&shorterMonitor.Contains(overlay.DoneButtonBounds),"cross-screen reverse drag leaves both actions on the release monitor");
   Post(overlay.Handle,0x007E,0,IntPtr.Zero);
   Check(overlay.LayoutChanged&&!overlay.Visible&&overlay.Result==null,"display changes cancel the frozen capture");
  }
  // Dragging outside the toolbar throws away the frozen selection and starts over.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,10));
   Post(overlay.Handle,0x0200,1,At(50,40));
   Post(overlay.Handle,0x0202,0,At(50,40));
   Application.DoEvents();
   Check(overlay.HasCapture,"first drag freezes a selection");
   Post(overlay.Handle,0x0201,1,At(150,100));
   Post(overlay.Handle,0x0200,1,At(170,120));
   Post(overlay.Handle,0x0202,0,At(170,120));
   Application.DoEvents();
   Check(overlay.HasCapture,"dragging outside the toolbar reselects");
   Post(overlay.Handle,0x0100,0x0D,IntPtr.Zero);
   Application.DoEvents();
   Check(overlay.Result!=null,"the new selection can finish");
   using(overlay.Result) Check(overlay.Result.Width==21&&overlay.Result.Height==21,"reselect replaces the crop");
  }
  // A click without a drag keeps the overlay open for the next attempt.
  using(var frame=Grid(120,90))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,120,90))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(20,20));
   Post(overlay.Handle,0x0202,0,At(20,20));
   Application.DoEvents();
   Check(overlay.Result==null&&overlay.Visible,"a click keeps the overlay open");
   // One-pixel-wide drag is a real selection.
   Post(overlay.Handle,0x0201,1,At(30,10));
   Post(overlay.Handle,0x0200,1,At(30,50));
   Post(overlay.Handle,0x0202,0,At(30,50));
   Application.DoEvents();
   Check(overlay.HasCapture,"one-pixel-wide selection freezes");
   Post(overlay.Handle,0x0100,0x0D,IntPtr.Zero);
   Application.DoEvents();
   Check(overlay.Result!=null&&overlay.Result.Width==1&&overlay.Result.Height==41,"one-pixel-wide selection");
   using(overlay.Result) Check(overlay.Result.GetPixel(0,0).ToArgb()==Pixel(30,10).ToArgb(),"one-pixel-wide pixels");
  }
  // Escape after a drag throws the frozen selection away.
  using(var frame=Grid(120,90))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,120,90))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,10));
   Post(overlay.Handle,0x0200,1,At(50,40));
   Post(overlay.Handle,0x0202,0,At(50,40));
   Application.DoEvents();
   Check(overlay.HasCapture,"drag freezes before cancel");
   Post(overlay.Handle,0x0100,0x1B,IntPtr.Zero);
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result==null&&!overlay.HasCapture,"Escape drops the frozen selection");
  }
  using(var frame=Grid(120,90))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,120,90))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0100,0x1B,IntPtr.Zero);
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result==null,"Escape cancels the capture");
  }
  // Right click cancels without a crop.
  using(var frame=Grid(120,90))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,120,90))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0204,0,At(20,20));
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result==null,"right click cancels the capture");
  }
  // Hotkey messages are recognized by window message and id, not by key data.
  Check(GlobalHotkey.IsHotkeyMessage(GlobalHotkey.WmHotkey,new IntPtr(0x7E01),0x7E01),"hotkey message matches its id");
  Check(!GlobalHotkey.IsHotkeyMessage(GlobalHotkey.WmHotkey,new IntPtr(0x7E02),0x7E01),"other hotkey ids are ignored");
  Check(!GlobalHotkey.IsHotkeyMessage(0x0100,new IntPtr(0x7E01),0x7E01),"non-hotkey messages are ignored");
  // The real registration path: a unique chord registers once, a second id on it is rejected, unregistering frees it again.
  using(var probe=new HotkeyProbe()){
   var hwnd=probe.Handle;
   const int mods=0x0001|0x0002, vk=0x79; // Ctrl+Alt+F10 stays clear of the product shortcut
   Check(GlobalHotkey.TryRegister(hwnd,0x7E01,mods,vk),"hotkey registration succeeds");
   Check(!GlobalHotkey.TryRegister(hwnd,0x7E02,mods,vk),"a duplicate chord is rejected");
   GlobalHotkey.Unregister(hwnd,0x7E01);
   Check(GlobalHotkey.TryRegister(hwnd,0x7E02,mods,vk),"unregistering frees the chord");
   GlobalHotkey.Unregister(hwnd,0x7E02);
   // A posted WM_HOTKEY reaches the window procedure the way the system delivers it.
   Post(hwnd,0x0312,0x7E01,IntPtr.Zero);
   Check(probe.Hits==1,"WM_HOTKEY is routed to the window");
  }
  using(var window=new MainWindow(null,new PreviewCache())){
   Check(window.Handle!=IntPtr.Zero,"the hidden window has a message queue for the tray");
   var flags=System.Reflection.BindingFlags.Instance|System.Reflection.BindingFlags.NonPublic;
   // Hold the capture guard so the test can exercise the tray entry without opening a screenshot dialog.
   typeof(MainWindow).GetField("capturing",flags).SetValue(window,true);
   ((ToolStripMenuItem)typeof(MainWindow).GetField("trayScreenshot",flags).GetValue(window)).PerformClick();
   Application.DoEvents();
   Check(!window.Visible,"the tray screenshot entry keeps FileLens hidden");
  }
  if(Environment.GetEnvironmentVariable("FILELENS_HOTKEY_TEST")=="1") CheckShortcutSettings();
  // Sidebar split: the tray grows with the window but always leaves the recent list usable.
  Check(ClipTrayLayout.PanelHeight(0)==0,"no room means no tray");
  Check(ClipTrayLayout.PanelHeight(31)==30&&ClipTrayLayout.RecentHeight(31,30)==0,"crowded sidebar keeps a paste button");
  Check(ClipTrayLayout.PanelHeight(271)==114&&ClipTrayLayout.RecentHeight(271,114)==149,"roomy sidebar splits the space");
  Check(ClipTrayLayout.PanelHeight(879)==200&&ClipTrayLayout.RecentHeight(879,200)==671,"tray is capped at its maximum");
  Check(ClipTrayLayout.ClampPanel(400,879)==400,"a dragged height is kept");
  Check(ClipTrayLayout.ClampPanel(2000,879)==827,"a dragged height leaves the recent minimum");
  Check(ClipTrayLayout.ClampPanel(10,879)==30,"a dragged height keeps the paste button");
  Check(ClipTrayLayout.ClampPanel(500,31)==30&&ClipTrayLayout.ClampPanel(10,20)==20,"a crowded sidebar clamps to the room it has");
  for(int available=1;available<=1400;available+=7){
   int panel=ClipTrayLayout.PanelHeight(available),recent=ClipTrayLayout.RecentHeight(available,panel);
   Check(panel>=Math.Min(ClipTrayLayout.MinPanel,available)&&panel<=Math.Min(available,ClipTrayLayout.MaxPanel),"tray stays inside its bounds at "+available);
   if(recent>0)Check(panel+recent+ClipTrayLayout.Gap<=available,"tray and list fit at "+available);
   else Check(panel<=available,"tray alone fits at "+available);
   if(available>=82)Check(recent>=ClipTrayLayout.RecentMinimum,"recent list keeps its minimum at "+available);
  }
  // Long capture math: a frame that scrolled up by n rows restitches exactly those n rows.
  using(var tall=new Bitmap(40,120,PixelFormat.Format32bppArgb)){
   for(int y=0;y<120;y++)for(int x=0;x<40;x++)tall.SetPixel(x,y,Color.FromArgb(255,(y*13)%256,(x*7)%256,((x+y)*5)%256));
   var signature=LongCaptureStitcher.RowSignature(tall);
   Check(signature.Length==120,"the signature covers every row");
   Check(LongCaptureStitcher.Locate(signature,signature.Length,signature,0,20)==0,"a still frame stays where it is");
   using(var moved=new Bitmap(40,120,PixelFormat.Format32bppArgb)){
    for(int y=0;y<113;y++)for(int x=0;x<40;x++)moved.SetPixel(x,y,tall.GetPixel(x,y+7));
    for(int y=113;y<120;y++)for(int x=0;x<40;x++)moved.SetPixel(x,y,Color.FromArgb(255,(y*29)%256,(x*11)%256,(x*y)%256));
    var movedSignature=LongCaptureStitcher.RowSignature(moved);
    Check(LongCaptureStitcher.Locate(signature,signature.Length,movedSignature,7,20)==7,"a scrolled frame is located seven rows further down");
    // The same page one frame earlier in time: the frame now sits above the stitches.
    var canvas=new uint[300];
    for(int i=0;i<canvas.Length;i++)canvas[i]=(uint)(i*2654435761u)^0x9E3779B9u;
    var back=new uint[120];
    Array.Copy(canvas,113,back,0,back.Length);
    Check(LongCaptureStitcher.Locate(canvas,240,back,120,20)==113,"a frame scrolled back is located above its last position");
    var fwd=new uint[120];
    Array.Copy(canvas,127,fwd,0,fwd.Length);
    Check(LongCaptureStitcher.Locate(canvas,240,fwd,120,20)==127,"a frame scrolled down is located below its last position");
    // A page that repeats its rows fits in several places; the motion of the last tick decides.
    var repeat=new uint[300];
    for(int i=0;i<repeat.Length;i++)repeat[i]=(uint)((i%8)*2654435761u+7);
    var tie=new uint[120];
    Array.Copy(repeat,104,tie,0,tie.Length);
    Check(LongCaptureStitcher.Locate(repeat,240,tie,100,20)==96,"repeating rows pick the nearest shift up when nothing says which way the page went");
    Check(LongCaptureStitcher.Locate(repeat,240,tie,100,20,4)==104,"rows that look alike are read along the motion of the last tick, not as a jump back");
    Check(LongCaptureStitcher.Locate(repeat,240,tie,100,20,-4)==96,"a flick back the other way still finds its own shift");
    // A frame that moved more than half its height in one tick is still stitched, not dropped.
    var ladder=new uint[300];
    for(int i=0;i<ladder.Length;i++)ladder[i]=(uint)(i*2654435761u)^0x85EBCA6Bu;
    var far=new uint[120];
    Array.Copy(ladder,170,far,0,far.Length);
    Check(LongCaptureStitcher.Locate(ladder,240,far,100,80,30)==170,"a fast flick is stitched, not thrown away");
    // The mirror image of that frame: the page went back up by seven rows.
   }
   using(var flat=new Bitmap(40,120,PixelFormat.Format32bppArgb)){
    using(var graphics=Graphics.FromImage(flat))graphics.Clear(Color.White);
    var flatSignature=LongCaptureStitcher.RowSignature(flat);
   Check(LongCaptureStitcher.Locate(flatSignature,flatSignature.Length,flatSignature,0,20)==0,"identical rows never stitch");
   }
  }
  // Frames from a scrolling page are appended bottom-up instead of replacing the canvas.
  using(var frame=Grid(120,120))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,120,120))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   int scroll=0;
   bool frameUnavailable=false,repaintTail=false;
   overlay.FrameSource=delegate{
    if(frameUnavailable)return null;
    // The live page is the page the drag froze: the selection starts at row 5 of a 120 tall page.
    var shot=new Bitmap(40,40,PixelFormat.Format32bppArgb);
    for(int y=0;y<40;y++)for(int x=0;x<40;x++){
     int row=5+y+scroll;
     if(row<0)row+=4096;
     shot.SetPixel(x,y,Pixel(5+x+(repaintTail&&row>=45?64:0),row));
    }
    return shot;
   };
   Post(overlay.Handle,0x0201,1,At(5,5));
   Post(overlay.Handle,0x0200,1,At(44,44));
   Post(overlay.Handle,0x0202,0,At(44,44));   // a 40x40 selection
   Application.DoEvents();
   Check(overlay.HasCapture,"the drag freezes before stitching");
   Check(overlay.CaptureRect.Width==40&&overlay.CaptureRect.Height==40,"the frozen selection is 40x40");
   var longBounds=overlay.LongButtonBounds;
   Post(overlay.Handle,0x0201,1,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Post(overlay.Handle,0x0202,0,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Application.DoEvents();
   Check(overlay.IsLongMode,"the long button starts stitching");
   // The fake page scrolls five rows at a time, so each tick appends exactly those rows.
   scroll=5; overlay.TickLongCapture();
   Check(overlay.LongHeight==45,"one scrolled frame appends five rows");
   scroll=10; overlay.TickLongCapture();
   Check(overlay.LongHeight==50,"a second scrolled frame appends five more");
   scroll=15; overlay.TickLongCapture();
   Check(overlay.LongHeight==55,"a third scrolled frame appends five more");
   frameUnavailable=true; overlay.TickLongCapture();
   Check(overlay.IsLongMode&&overlay.LongHeight==55,"a failed screen read keeps the long capture open");
   frameUnavailable=false;
   // Scrolling back towards the top takes rows away again instead of padding the stitch.
   scroll=10; overlay.TickLongCapture();
   Check(overlay.LongHeight==50,"scrolling back removes five rows");
   scroll=5; overlay.TickLongCapture();
   Check(overlay.LongHeight==45,"scrolling back further removes five more");
   scroll=0; overlay.TickLongCapture();
   Check(overlay.LongHeight==40,"scrolling back to the start returns the frozen crop");
   scroll=15; overlay.TickLongCapture();
   Check(overlay.LongHeight==55,"scrolling forward again re-appends the rows");
   // Crossing the start can trim the stitch only when the frame still overlaps the crop.
   scroll=-35; overlay.TickLongCapture();
   Check(overlay.LongHeight==55,"a frame without enough overlap keeps the last confirmed height");
   scroll=-10; overlay.TickLongCapture();
   Check(overlay.LongHeight==40,"scrolling past the start trims back to the frozen crop");
   scroll=0; overlay.TickLongCapture();
   Check(overlay.LongHeight==40,"coming back to the start trims the extra rows, got "+overlay.LongHeight);
   scroll=5; overlay.TickLongCapture();
   Check(overlay.LongHeight==45,"rows seen above the start are not stitched twice, got "+overlay.LongHeight);
   scroll=15; overlay.TickLongCapture();
   Check(overlay.LongHeight==55,"the stitch grows again after the detour");
   Check(overlay.IsLongMode,"stitching stays open while the page still moves");
   Check(overlay.PreviewSource!=null&&overlay.PreviewSource.Height>=55,"the live preview shows the stitched canvas");
   // The card beside the frame previews the stitch; a frame with no room beside it gets no card.
   var card=overlay.PreviewBounds;
   Check(card.IsEmpty||(overlay.ClientRectangle.Contains(card)&&!card.IntersectsWith(overlay.LongRegion)&&!card.IntersectsWith(overlay.FinishBarBounds)),"the live preview never covers the capture or the hint bar");
   // A pause must not end the stitch: only the user does.
   for(int quiet=0;quiet<80;quiet++) overlay.TickLongCapture();
   Application.DoEvents();
   Check(overlay.IsLongMode,"a paused page keeps stitching open");
   Check(overlay.LongHeight==55,"a paused page appends nothing");
   scroll=0; overlay.TickLongCapture();
   repaintTail=true; scroll=15; overlay.TickLongCapture();
   Check(overlay.LongHeight==55&&overlay.PreviewSource.GetPixel(3,44).ToArgb()==Pixel(72,49).ToArgb(),
        "content that repainted below the rollback is captured again");
   scroll=0; overlay.TickLongCapture();
   repaintTail=false; scroll=15; overlay.TickLongCapture();
   scroll=30; overlay.TickLongCapture();
   scroll=45; overlay.TickLongCapture();
   Check(overlay.LongHeight==85,"the first pass records the full 85 rows");
   for(int reverse=0;reverse<2;reverse++){
    scroll=0; overlay.TickLongCapture();
    Check(overlay.LongHeight==40,"a fast rollback returns to the starting crop");
    scroll=45; overlay.TickLongCapture();
    Check(overlay.LongHeight==85,"a fast return can match rows already seen before the rollback");
   }
   scroll=140; overlay.TickLongCapture();
   Check(overlay.LongHeight==85,"a jump past all confirmed rows leaves the stitch intact");
   scroll=60; overlay.TickLongCapture();
   Check(overlay.LongHeight==100,"the stitch appends new rows after revisiting a confirmed span");
   scroll=15; overlay.TickLongCapture();
   scroll=70; // Finish before the next timer tick has captured this last wheel movement.
   Post(overlay.Handle,0x0100,0x20,IntPtr.Zero);   // Space ends it
   Application.DoEvents();
   Check(!overlay.IsLongMode,"space finishes the stitch");
   Check(overlay.LongResult,"the stitched capture is flagged as long");
   Check(overlay.CaptureHeight==110,"finishing samples the last visible position and adds its new rows");
   var stitched=overlay.CaptureImage;
   {
    for(int y=0;y<stitched.Height;y++)
     Check(stitched.GetPixel(3,y).ToArgb()==Pixel(8,5+y).ToArgb(),"the result has the correct page pixel on row "+y);
   }
   overlay.StopLongTimer();
   Post(overlay.Handle,0x0100,0x1B,IntPtr.Zero);
   Application.DoEvents();
  }
  // Repeated rows fit four pixels in either direction. Use the wheel to resolve a reversal.
  var wheelArea=new Rectangle(0,0,200,150);
  using(var page=new Form { FormBorderStyle=FormBorderStyle.None, StartPosition=FormStartPosition.Manual, Bounds=wheelArea })
  using(var frame=new Bitmap(wheelArea.Width,wheelArea.Height,PixelFormat.Format32bppArgb))
  using(var overlay=new ScreenCaptureOverlay(frame,wheelArea)){
   for(int y=0;y<frame.Height;y++)for(int x=0;x<frame.Width;x++)frame.SetPixel(x,y,Pixel(x,y%8));
   int scroll=0;
   page.MouseWheel+=delegate(object sender,MouseEventArgs e){scroll-=Math.Sign(e.Delta)*4;};
   overlay.FrameSource=delegate{return frame.Clone(new Rectangle(5,5+scroll,40,40),PixelFormat.Format32bppArgb);};
   page.Show();
   overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(5,5));
   Post(overlay.Handle,0x0200,1,At(44,44));
   Post(overlay.Handle,0x0202,0,At(44,44));
   var button=overlay.LongButtonBounds;
   IntPtr click=At(button.Left+button.Width/2,button.Top+button.Height/2);
   Post(overlay.Handle,0x0201,1,click);
   Post(overlay.Handle,0x0202,0,click);
   overlay.StopLongTimer();
   overlay.Refresh();
   IntPtr wheel=At(24,24);
   Post(overlay.Handle,0x020A,-120<<16,wheel);
   Check(scroll==4,"the down wheel reaches the page");
   overlay.TickLongCapture();
   Check(overlay.LongHeight==44,"the down wheel appends four rows");
   Post(overlay.Handle,0x020A,120<<16,wheel);
   Check(scroll==0,"the up wheel reaches the page");
   overlay.TickLongCapture();
   Check(overlay.LongHeight==40,"the up wheel trims four rows on a repeating page");
   Post(overlay.Handle,0x020A,-120<<16,wheel);
   overlay.TickLongCapture();
   overlay.TickLongCapture();
   Check(overlay.LongHeight==44,"a stationary repeating page does not append rows");
  }
  // The page can move on between the freeze and the long button: the seam still continues the crop.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   int scroll=0;
   overlay.FrameSource=delegate{
    var shot=new Bitmap(40,40,PixelFormat.Format32bppArgb);
    for(int y=0;y<40;y++)for(int x=0;x<40;x++){int row=5+y+scroll;if(row<0)row+=4096;shot.SetPixel(x,y,Pixel(5+x,row));}
    return shot;
   };
   Post(overlay.Handle,0x0201,1,At(5,5));
   Post(overlay.Handle,0x0200,1,At(44,44));
   Post(overlay.Handle,0x0202,0,At(44,44));
   Application.DoEvents();
   Check(overlay.HasCapture,"the drag freezes before the page moves again");
   scroll=5;   // the page kept scrolling while the toolbar was up
   var longBounds=overlay.LongButtonBounds;
   Post(overlay.Handle,0x0201,1,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Post(overlay.Handle,0x0202,0,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Application.DoEvents();
   Check(overlay.IsLongMode,"stitching starts on a page that already moved");
   overlay.TickLongCapture();
   Check(overlay.LongHeight==45,"rows the page moved before the long button are appended once");
   scroll=20; overlay.TickLongCapture();
   Check(overlay.LongHeight==60,"a page that keeps moving appends the rows it moved");
   Post(overlay.Handle,0x0100,0x20,IntPtr.Zero);   // Space ends it
   Application.DoEvents();
   Check(overlay.CaptureHeight==60,"the stitch is the crop plus the rows below it");
   var movedStitch=overlay.CaptureImage;
   Check(movedStitch.GetPixel(3,0).ToArgb()==Pixel(8,5).ToArgb(),"the frozen crop still starts the stitch");
   Check(movedStitch.GetPixel(3,39).ToArgb()==Pixel(8,44).ToArgb(),"the frozen crop keeps its last row");
   Check(movedStitch.GetPixel(3,44).ToArgb()==Pixel(8,49).ToArgb(),"the seam continues the page instead of repeating it");
   Check(movedStitch.GetPixel(3,59).ToArgb()==Pixel(8,64).ToArgb(),"the stitch ends on the row the page shows");
   overlay.StopLongTimer();
   Post(overlay.Handle,0x0100,0x1B,IntPtr.Zero);
   Application.DoEvents();
  }
  // The bottom of the shorter monitor is followed by a gap in the virtual desktop.
  var splitDesktop=new Rectangle(0,0,900,600);
  var splitMonitors=new[]{new Rectangle(0,0,500,400),new Rectangle(500,200,400,400)};
  using(var overlay=new ScreenCaptureOverlay(Page(900,600),splitDesktop,splitMonitors)){
   overlay.Opacity=0.01; overlay.Show();
   Post(overlay.Handle,0x0201,1,At(40,269));
   Post(overlay.Handle,0x0202,0,At(320,399));
   var button=overlay.LongButtonBounds;
   var click=At(button.Left+button.Width/2,button.Top+button.Height/2);
   Post(overlay.Handle,0x0201,1,click);
   Post(overlay.Handle,0x0202,0,click);
   overlay.StopLongTimer();
   var bar=overlay.FinishBarBounds;
   var preview=overlay.PreviewBounds;
   Check(overlay.IsLongMode&&!bar.IsEmpty&&splitMonitors[0].Contains(bar)&&bar.Bottom<269,"the finish bar flips above the frame at the visible monitor edge");
   Check(!preview.IsEmpty&&splitMonitors[0].Contains(preview)&&!preview.IntersectsWith(bar),"the preview stays on the visible monitor, clear of the finish bar");
   click=At(bar.Left+bar.Width/2,bar.Top+bar.Height/2);
   Post(overlay.Handle,0x0201,1,click);
   Post(overlay.Handle,0x0202,0,click);
   Check(overlay.LongResult&&splitMonitors[0].Contains(overlay.CaptureRect),"the final image preview stays on the selected monitor");
   var finalActions=overlay.Controls.Find("confirmLongCapture",false);
   Check(finalActions.Length==1&&finalActions[0].Visible,"the separate confirmation is visible after stitching");
   Check(splitMonitors[0].Contains(overlay.SaveButtonBounds)&&splitMonitors[0].Contains(overlay.DoneButtonBounds),
        "both final actions stay on the selected monitor");
   Post(overlay.Handle,0x0201,1,At(40,0));
   Post(overlay.Handle,0x0202,0,At(320,399));
   Check(!finalActions[0].Visible,"reselecting hides the previous result's confirmation");
   button=overlay.LongButtonBounds;
   click=At(button.Left+button.Width/2,button.Top+button.Height/2);
   Post(overlay.Handle,0x0201,1,click);
   Post(overlay.Handle,0x0202,0,click);
   overlay.StopLongTimer();
   bar=overlay.FinishBarBounds;
   Check(overlay.IsLongMode&&splitMonitors[0].Contains(bar)&&bar.Left>320,"a full-height selection has a clickable bar to its side");
  }
  // The toolbar offers long capture and the overlay enters the stitching mode.
  using(var frame=Grid(200,150))
  using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,200,150))){
   overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
   Post(overlay.Handle,0x0201,1,At(10,10));
   Post(overlay.Handle,0x0200,1,At(80,60));
   Post(overlay.Handle,0x0202,0,At(80,60));
   Application.DoEvents();
   Check(overlay.HasCapture,"the drag freezes before long capture");
   var longBounds=overlay.LongButtonBounds;
   Check(longBounds.Width>0&&overlay.ClientRectangle.Contains(longBounds),"the long button stays inside the overlay");
   Check(longBounds.Left>overlay.SaveButtonBounds.Left&&longBounds.Right<overlay.DoneButtonBounds.Left,"the long button sits between save and done");
   Post(overlay.Handle,0x0201,1,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Post(overlay.Handle,0x0202,0,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
   Application.DoEvents();
   Check(overlay.IsLongMode,"the long button starts stitching");
   Check(overlay.LongRegion.Width==71&&overlay.LongRegion.Height==51,"stitching keeps the frozen region");
   var recognition=overlay.Controls.Find("recognizeCaptureText",false);
   Check(recognition.Length==1&&recognition[0] is Button&&!recognition[0].Visible,"the OCR button stays out of live stitching");
   var pin=(Button)overlay.Controls["pinCapture"];
   Check(!pin.Visible,"pin stays hidden until stitching finishes");
   // The card beside the frame previews the stitch; a frame with no room beside it gets no card.
   var card=overlay.PreviewBounds;
   Check(card.IsEmpty||(overlay.ClientRectangle.Contains(card)&&!card.IntersectsWith(overlay.LongRegion)&&!card.IntersectsWith(overlay.FinishBarBounds)),"the live preview never covers the capture or the hint bar");
   // The hint bar stays clickable while the rest of the layer passes the mouse through.
   var bar=overlay.FinishBarBounds;
   Check(bar.Width>0&&overlay.ClientRectangle.Contains(bar),"the finish bar stays on screen");
   Check(!bar.IntersectsWith(overlay.LongRegion),"the finish bar sits outside the captured region");
   bar=overlay.FinishBarBounds;
   Post(overlay.Handle,0x0201,1,At(bar.Left+bar.Width/2,bar.Top+bar.Height/2));
   Post(overlay.Handle,0x0202,0,At(bar.Left+bar.Width/2,bar.Top+bar.Height/2));
   Application.DoEvents();
   Check(!overlay.IsLongMode&&overlay.Visible&&overlay.HasCapture,"clicking the hint bar leaves the stitched image on screen");
   Check(overlay.LongResult&&overlay.CaptureHeight==51,"a still page stitches its own height");
   Check(overlay.PreviewBounds.IsEmpty,"finishing clears the live preview");
   var actions=overlay.Controls.Find("confirmLongCapture",false);
   Check(actions.Length==1&&actions[0] is Button,"the final preview has a standalone native confirmation button");
   var confirm=(Button)actions[0];
   Check(confirm.Visible&&confirm.Text.Contains("确定")&&confirm.TabStop&&confirm.Height>=36,"the confirmation is prominent and keyboard reachable");
   Check(overlay.ClientRectangle.Contains(confirm.Bounds)&&confirm.Top>overlay.CaptureRect.Bottom,"the full button fits below the image on a short display");
   Check(overlay.SaveButtonBounds.Right<confirm.Left&&overlay.LongButtonBounds.IsEmpty,"save is separate and the final preview has no scrolling action");
   Check(recognition[0].Visible&&recognition[0].AccessibleName=="识别截图文字"&&
        overlay.SaveButtonBounds.Right<recognition[0].Left&&recognition[0].Right<confirm.Left,
        "the long-result OCR action is reachable without covering the save or confirmation buttons");
   CheckInlineOcr(overlay,(Button)recognition[0]);
   Check(pin.Visible&&pin.Left>recognition[0].Right&&pin.Right<confirm.Left,"pin fits on the final long capture toolbar");
   var location=overlay.PointToScreen(overlay.CaptureRect.Location);
   pin.PerformClick();
   Application.DoEvents();
   Check(!overlay.Visible&&overlay.Result!=null&&overlay.PinLocation==location,"pin finishes and transfers the entire stitched capture");
   using(var pinned=PinnedScreenshotWindow.ShowCapture(overlay.Result,location,overlay.PinnedRecognition)){
    var view=(SelectablePictureBox)pinned.Controls["pinnedPicture"];
    Check(view.Image.Width==71&&view.Image.Height==51,"the stitched capture keeps its pixels");
    Check(pinned.TextToCopy()=="甲乙","the pin reuses OCR already completed in the overlay");
   }
  }

   // On a full-size overlay the preview sits beside the frame and shows the stitched pixels.
   using(var frame=Page(900,600))
   using(var overlay=new ScreenCaptureOverlay(frame,new Rectangle(0,0,900,600))){
    overlay.Opacity=0.01; overlay.Show(); Application.DoEvents();
    int scroll=0;
    overlay.FrameSource=delegate{
     var shot=new Bitmap(401,301,PixelFormat.Format32bppArgb);
     for(int y=0;y<301;y++)for(int x=0;x<401;x++){int row=100+y+scroll;if(row<0)row+=4096;shot.SetPixel(x,y,PageColor(100+x,row));}
     return shot;
    };
    Post(overlay.Handle,0x0201,1,At(100,100));
    Post(overlay.Handle,0x0200,1,At(500,400));
    Post(overlay.Handle,0x0202,0,At(500,400));
    Application.DoEvents();
    var longBounds=overlay.LongButtonBounds;
    Post(overlay.Handle,0x0201,1,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
    Post(overlay.Handle,0x0202,0,At(longBounds.Left+longBounds.Width/2,longBounds.Top+longBounds.Height/2));
    Application.DoEvents();
    Check(overlay.IsLongMode,"a full-size overlay starts stitching");
    scroll=60; overlay.TickLongCapture();
    Application.DoEvents();
    var card=overlay.PreviewBounds;
    Check(!card.IsEmpty,"the live preview has room beside the frame");
    Check(card.Width>=150&&card.Width<=720&&card.Height>=120&&card.Height<=960,"the live preview keeps a readable size");
   Check(card.Width>250,"the live preview takes the free band beside the frame");
   Check(card.Height>=120,"the live preview keeps a readable height");
   Check(card.Height<overlay.ClientSize.Height-40,"the live preview hugs the stitch instead of a tall empty box");
    Check(card.Left>=overlay.LongRegion.Right,"the live preview sits to the right of the frame");
    Check(overlay.ClientRectangle.Contains(card),"the live preview stays on screen");
    Check(!card.IntersectsWith(overlay.FinishBarBounds),"the live preview never covers the hint bar");
    using(var shot=new Bitmap(900,600,PixelFormat.Format32bppArgb)){
     overlay.DrawToBitmap(shot,new Rectangle(0,0,900,600));
     Check(shot.GetPixel(card.Left+card.Width/2,card.Top+card.Height-6).ToArgb()!=Color.Fuchsia.ToArgb(),"the live preview paints the stitch, not the key colour");
     Check(shot.GetPixel(card.Left-6,card.Top+8).ToArgb()==Color.Fuchsia.ToArgb(),"the area between frame and preview stays transparent");
     // The long frame is the ordinary thin outline, not a wide band with corner brackets.
     var region=overlay.LongRegion;
     Check(shot.GetPixel(region.Left-1,region.Top+region.Height/2).ToArgb()==Color.White.ToArgb(),"the long frame is a thin white outline on the region edge");
     Check(shot.GetPixel(region.Left-2,region.Top+region.Height/2).ToArgb()==Color.Black.ToArgb(),"the long frame carries a dark hairline so a white page still shows it");
     Check(shot.GetPixel(region.Right,region.Top+region.Height/2).ToArgb()==Color.White.ToArgb(),"the long frame stays outside the region on its right edge");
     Check(shot.GetPixel(region.Left+region.Width/2,region.Bottom).ToArgb()==Color.White.ToArgb(),"the long frame stays outside the region on its bottom edge");
     Check(shot.GetPixel(region.Right+1,region.Top+region.Height/2).ToArgb()==Color.Black.ToArgb(),"the dark hairline follows the frame on the right edge");
     Check(shot.GetPixel(region.Left+region.Width/2,region.Bottom+1).ToArgb()==Color.Black.ToArgb(),"the dark hairline follows the frame on the bottom edge");
     Check(shot.GetPixel(region.Left-4,region.Top+region.Height/2).ToArgb()==Color.Fuchsia.ToArgb(),"the long frame stays thin, so the page keeps showing around it");
     Check(shot.GetPixel(region.Left-7,region.Top).ToArgb()==Color.Fuchsia.ToArgb(),"the long frame draws no bracket outside the corner");
    }
    Post(overlay.Handle,0x0100,0x20,IntPtr.Zero);
    Application.DoEvents();
    Check(overlay.PreviewBounds.IsEmpty,"finishing the stitch clears the card");
    var actions=overlay.Controls.Find("confirmLongCapture",false);
    Check(actions.Length==1&&actions[0] is Button,"the normal-size preview has a confirmation control");
    ((Button)actions[0]).PerformClick();
    Check(!overlay.Visible&&overlay.Result!=null,"the standalone button confirms the long capture");
    using(overlay.Result) Check(overlay.Result.Width==401&&overlay.Result.Height==361,"the confirmation preserves the full-size stitched result");
   }
  // Saving honours the extension and reports a usable error.
  string tempDir=Path.Combine(Path.GetTempPath(),"filelens-save-"+Guid.NewGuid().ToString("N"));
  Directory.CreateDirectory(tempDir);
  try{
   using(var image=Grid(20,15)){
    string error;
    string png=Path.Combine(tempDir,"shot.png");
    Check(ScreenCaptureOverlay.SaveImage(image,png,out error),"png save");
    using(var loaded=new Bitmap(png)){
     Check(loaded.Width==20&&loaded.Height==15,"png size");
     Check(loaded.GetPixel(3,4).ToArgb()==Pixel(3,4).ToArgb(),"png pixels");
    }
    string jpg=Path.Combine(tempDir,"shot.jpg");
    Check(ScreenCaptureOverlay.SaveImage(image,jpg,out error),"jpg save");
    using(var loaded=new Bitmap(jpg)) Check(loaded.Width==20&&loaded.Height==15,"jpg size");
    string bmp=Path.Combine(tempDir,"shot.bmp");
    Check(ScreenCaptureOverlay.SaveImage(image,bmp,out error),"bmp save");
    using(var loaded=new Bitmap(bmp)) Check(loaded.Width==20&&loaded.Height==15,"bmp size");
    Check(!ScreenCaptureOverlay.SaveImage(image,Path.Combine(tempDir,"missing","shot.png"),out error)&&!String.IsNullOrEmpty(error),"missing folder reports an error");
    Check(!ScreenCaptureOverlay.SaveImage(image,"",out error)&&!String.IsNullOrEmpty(error),"empty path is rejected");
   }
  } finally { Directory.Delete(tempDir,true); }
  Console.WriteLine("Screenshot overlay tests passed.");
  // Live capture is opt-in: it needs a desktop and is not deterministic.
  if(Environment.GetEnvironmentVariable("FILELENS_LIVE")=="1"){
   using(new DpiAwarenessScope()){
    var area=ScreenGeometry.VirtualDesktop();
    Check(area.Width>0&&area.Height>0,"live desktop bounds");
    using(var shot=ScreenCaptureOverlay.Grab(area)){
     Check(shot.Width==area.Width&&shot.Height==area.Height,"live frame matches the desktop");
     int distinct=0; Color first=shot.GetPixel(0,0);
     for(int y=1;y<20&&distinct<3;y++)for(int x=1;x<20;x++)if(shot.GetPixel(x*Math.Max(1,shot.Width/20),y*Math.Max(1,shot.Height/20)).ToArgb()!=first.ToArgb()){distinct++;break;}
     Check(distinct>0,"live frame carries desktop content");
     var path=Environment.GetEnvironmentVariable("FILELENS_LIVE_PNG");
     if(!String.IsNullOrEmpty(path))shot.Save(path,System.Drawing.Imaging.ImageFormat.Png);
    }
   }
   Console.WriteLine("Live capture tests passed.");
  }
  Console.WriteLine("Screenshot geometry tests passed.");
 }
 static void CheckShortcutSettings(){
  string settings=@"Software\FileLensScreenshotTest-"+Guid.NewGuid().ToString("N");
  Keys custom=Keys.Control|Keys.Alt|Keys.F10;
  Keys conflict=Keys.Control|Keys.Alt|Keys.F9;
  try {
   Check(GlobalHotkey.LoadScreenshotShortcut(settings)==GlobalHotkey.DefaultScreenshotShortcut,"missing settings use the default");
   using(var probe=new HotkeyProbe())
   using(var window=new MainWindow(null,new PreviewCache(),settings)){
    Check(GlobalHotkey.TryRegisterScreenshot(probe.Handle,0x7E01,conflict),"reserve a conflicting shortcut");
    using(var dialog=new ScreenshotShortcutDialog(GlobalHotkey.DefaultScreenshotShortcut,window.CheckScreenshotShortcut,window.ChangeScreenshotShortcut)){
     dialog.StartPosition=FormStartPosition.Manual;
     dialog.Location=new Point(-3000,-3000);
     dialog.Show();
     var modifiers=(ComboBox)dialog.Controls["shortcutModifiers"];
     var key=(ComboBox)dialog.Controls["shortcutKey"];
     var status=dialog.Controls["shortcutStatus"];
     var save=(Button)dialog.AcceptButton;
     Check(modifiers.DropDownStyle==ComboBoxStyle.DropDownList&&key.DropDownStyle==ComboBoxStyle.DropDownList,"shortcut choices use dropdown lists");
     modifiers.SelectedItem=Keys.Alt;
     Check(!key.Items.Contains(Keys.S)&&!key.Items.Contains(Keys.F4)&&key.Items.Contains(Keys.F9),"choices follow the selected modifiers and exclude reserved keys");
     modifiers.SelectedItem=Keys.Control|Keys.Alt;
     key.SelectedItem=Keys.F9;
     Check(!save.Enabled&&status.Text.Contains("已被占用"),"selecting a reserved shortcut shows the conflict immediately");
     key.SelectedItem=Keys.F10;
     Check(save.Enabled,"an available selection can be saved");
     Check(GlobalHotkey.LoadScreenshotShortcut(settings)==GlobalHotkey.DefaultScreenshotShortcut,"selecting does not save the shortcut");
     Check(GlobalHotkey.TryRegisterScreenshot(probe.Handle,0x7E02,custom),"checking a selection releases the temporary registration");
     save.PerformClick();
     Check(dialog.DialogResult!=DialogResult.OK&&status.Text.Contains("已被占用"),"Save rechecks for a newly occupied shortcut");
     Check(GlobalHotkey.LoadScreenshotShortcut(settings)==GlobalHotkey.DefaultScreenshotShortcut,"a late collision leaves the setting unchanged");
     GlobalHotkey.Unregister(probe.Handle,0x7E02);
     save.PerformClick();
     Check(dialog.DialogResult==DialogResult.OK,"Save applies the available shortcut");
    }
    Check(window.Controls.Find("desktopScreenshot",true)[0].Text.Contains("Ctrl+Alt+F10"),"button shows the new shortcut");
    Check(window.ChangeScreenshotShortcut(conflict)!=null,"occupied shortcut is rejected");
    Check(window.ChangeScreenshotShortcut(Keys.Control|Keys.Shift|Keys.C)!=null,"diagnostics shortcut is reserved");
    Check(!GlobalHotkey.TryRegisterScreenshot(probe.Handle,0x7E02,custom),"previous shortcut remains registered after rejection");
    Check(GlobalHotkey.LoadScreenshotShortcut(settings)==custom,"rejected changes leave the saved shortcut intact");
   }
   using(var reopened=new MainWindow(null,new PreviewCache(),settings)){
    Check(reopened.Controls.Find("desktopScreenshot",true)[0].Text.Contains("Ctrl+Alt+F10"),"new window loads the saved shortcut");
    string resetError=reopened.ChangeScreenshotShortcut(GlobalHotkey.DefaultScreenshotShortcut);
    Check(GlobalHotkey.LoadScreenshotShortcut(settings)==(resetError==null ? GlobalHotkey.DefaultScreenshotShortcut : custom),
        "reset saves the default only if registration succeeds");
   }
   using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(settings,true))
    key.SetValue("ScreenshotShortcut",(int)Keys.F12);
   Check(GlobalHotkey.LoadScreenshotShortcut(settings)==GlobalHotkey.DefaultScreenshotShortcut,"invalid settings fall back to the default");
   Console.WriteLine("Screenshot shortcut dropdown, availability checks and persistence passed.");
  } finally { Microsoft.Win32.Registry.CurrentUser.DeleteSubKey(settings,false); }
 }
}
