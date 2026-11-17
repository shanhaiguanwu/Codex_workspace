using System;using System.Drawing;using System.IO;using System.Reflection;using System.Threading;using System.Windows.Forms;using FileLens;
class ImageCopyTests{
 static readonly BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 static object Get(MainWindow w,string n){return typeof(MainWindow).GetField(n,Flags).GetValue(w);}static object Call(MainWindow w,string n,params object[] args){return typeof(MainWindow).GetMethod(n,Flags).Invoke(w,args);}
 static string ScreenshotName(MainWindow window){
  var clip=((System.Collections.IList)Get(window,"clipItems"))[0];
  var time=(DateTime)clip.GetType().GetField("Time").GetValue(clip);
  return "截图 "+time.ToString("HH:mm:ss.fff",System.Globalization.CultureInfo.InvariantCulture);
 }
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}static void Wait(Func<bool> ready){var watch=System.Diagnostics.Stopwatch.StartNew();while(!ready()&&watch.ElapsedMilliseconds<70000){Application.DoEvents();Thread.Sleep(10);}Check(ready(),"OCR image copy timed out");}
 static void Drag(SelectablePictureBox picture,int first,int last){RectangleF a=picture.ScreenBox(picture.TextLayer[first]),b=picture.ScreenBox(picture.TextLayer[last]);Point start=Point.Round(new PointF(a.Left+a.Width/2,a.Top+a.Height/2)),end=Point.Round(new PointF(b.Left+b.Width/2,b.Top+b.Height/2));foreach(string name in new[]{"OnMouseDown","OnMouseMove","OnMouseUp"}){Point point=name=="OnMouseDown"?start:end;typeof(SelectablePictureBox).GetMethod(name,Flags).Invoke(picture,new object[]{new MouseEventArgs(MouseButtons.Left,1,point.X,point.Y,0)});}}
 [STAThread]static int Main(){string temp=Path.Combine(Path.GetTempPath(),"FileLensImageCopy-"+Guid.NewGuid().ToString("N"));try{Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Application.EnableVisualStyles();Directory.CreateDirectory(temp);using(var w=new MainWindow(null,new PreviewCache(Path.Combine(temp,"cache")))){
  w.StartPosition=FormStartPosition.Manual;w.Location=new Point(-3000,-3000);w.Show();var picture=(SelectablePictureBox)Get(w,"picture");var pan=(Button)Get(w,"panToggle");var copy=(Button)Get(w,"copyContent");
  Call(w,"SetPanMode",true);Check(picture.PanMode&&pan.BackColor==Color.Black,"Precondition: previous document was in drag mode");Call(w,"LoadFile",Path.GetFullPath("Assets/test-fixtures/ocr/中文图片.png"));Check(!picture.PanMode&&pan.BackColor==Color.White&&pan.FlatAppearance.MouseOverBackColor==Color.White,"New image restores left-button text selection and toolbar state");
  Wait(()=>!(bool)Get(w,"loadingPage")&&picture.Image!=null&&picture.TextLayer.Count>5);Check(picture.Visible&&!((Control)Get(w,"preview")).Visible,"Image remains directly visible while text is selectable");string full=(string)Call(w,"ContentToCopy");Check(full.Contains("中文内容可以选择复制")&&full.Contains("FileLens OCR")&&full.Contains("12345"),"Whole-image copy includes actual Chinese, English and digits from OCR");Check(copy.Enabled&&copy.Text=="复制图片文字"&&((Button)Get(w,"copyImage")).Enabled,"Image and recognized text have distinct copy actions");
  Call(w,"OpenImagePreview");Application.DoEvents();Check(w.OwnedForms.Length==1,"Independent image preview opens with real OCR");
  var popup=(ImagePreviewWindow)w.OwnedForms[0];var popupPicture=(SelectablePictureBox)typeof(ImagePreviewWindow).GetField("imageView",Flags).GetValue(popup);
  var popupCopy=(Button)typeof(ImagePreviewWindow).GetField("copyText",Flags).GetValue(popup);var popupDrag=(Button)typeof(ImagePreviewWindow).GetField("dragToggle",Flags).GetValue(popup);
  var textToCopy=typeof(ImagePreviewWindow).GetMethod("TextToCopy",Flags);
  Check(popupPicture.TextLayer.Count==picture.TextLayer.Count&&!popupPicture.PanMode&&popupCopy.Enabled,"Preview owns OCR boxes and defaults to text selection");
  Check((string)textToCopy.Invoke(popup,null)==full,"Preview copies complete recognized text without a selection");
  Drag(popupPicture,1,3);Check((string)textToCopy.Invoke(popup,null)=="片文字"&&popupCopy.Text=="复制选中","Preview drag selects Chinese text directly from pixels");
  popupDrag.PerformClick();Check(popupPicture.PanMode&&popupDrag.BackColor==Color.Black,"Preview retains explicit left-drag mode");popupDrag.PerformClick();Check(!popupPicture.PanMode,"Preview restores text-selection mode");
  typeof(ImagePreviewWindow).GetMethod("ZoomImage",Flags).Invoke(popup,new object[]{2.0,new Point(250,180)});Drag(popupPicture,1,3);Check((string)textToCopy.Invoke(popup,null)=="片文字","Preview text boxes follow zoom and scrolling");
  object[] selectAll={new Message(),Keys.Control|Keys.A};typeof(ImagePreviewWindow).GetMethod("ProcessCmdKey",Flags).Invoke(popup,selectAll);Check(popupPicture.HasSelection&&popupPicture.SelectedText.Contains("FileLens OCR"),"Preview Ctrl+A selects its own text layer");
  popup.Size=new Size(760,560);Application.DoEvents();Drag(popupPicture,1,3);Check((string)textToCopy.Invoke(popup,null)=="片文字","Preview selection stays aligned after resize");
  Directory.CreateDirectory(".impeccable/review");using(var capture=new Bitmap(popup.Width,popup.Height)){popup.DrawToBitmap(capture,new Rectangle(Point.Empty,popup.Size));capture.Save(".impeccable/review/image-preview-text.png");}
  Drag(picture,1,3);Check(picture.HasSelection&&copy.Text=="复制选中"&&(string)Call(w,"ContentToCopy")=="片文字","Left drag directly selects only requested Chinese characters");
  int first=-1,last=-1;for(int i=0;i<picture.TextLayer.Count;i++)if(picture.TextLayer[i].Line==2){if(first<0)first=i;if(picture.TextLayer[i].Text=="R"){last=i;break;}}Check(first>=0&&last>=first,"English OCR boxes exist");Drag(picture,first,last);Check((string)Call(w,"ContentToCopy")=="FileLens OCR","English selection retains spaces");Drag(picture,last,first);Check((string)Call(w,"ContentToCopy")=="FileLens OCR","Reverse selection copies same English text");
  w.Width=760;Application.DoEvents();Drag(picture,1,3);Check((string)Call(w,"ContentToCopy")=="片文字","Selection stays aligned after resize");picture.ClearSelection();Check((string)Call(w,"ContentToCopy")==full&&copy.Text=="复制图片文字","Clearing selection restores whole-image text copy");
  Call(w,"SetPanMode",true);Check(picture.PanMode,"Explicit image dragging remains available");Call(w,"SetPanMode",false);Check(!picture.PanMode,"User can restore text selection");
  Call(w,"LoadFile",Path.GetFullPath("Assets/test-fixtures/ocr/blank.png"));Wait(()=>!(bool)Get(w,"loadingPage")&&picture.Image!=null);Check(!copy.Enabled&&((Button)Get(w,"copyImage")).Enabled&&String.IsNullOrEmpty((string)Call(w,"ContentToCopy")),"Textless image never copies stale OCR from previous image");
  var tabs=(FlowLayoutPanel)Get(w,"imageTabs");
  Check(tabs.Visible&&tabs.Controls.Count==2,"two disk images have separate tabs");
  var firstTab=(Button)tabs.Controls[0].Controls[0];
  firstTab.PerformClick();
  Check(!((bool)Get(w,"loadingPage"))&&picture.Image!=null&&firstTab.BackColor==Color.Black,"switching back reuses the current image cache");
  Check((string)Call(w,"ContentToCopy")==full,"switching tabs restores the original OCR text");
  Call(w,"LoadFile",Path.GetFullPath("Assets/test-fixtures/ocr/中文图片.png"));
  Check(tabs.Controls.Count==2,"reopening the same path selects its existing tab");
  string editedImage=Path.Combine(temp,"edited.png");
  File.Copy("Assets/test-fixtures/ocr/blank.png",editedImage);
  Call(w,"LoadFile",editedImage);Wait(()=>!(bool)Get(w,"loadingPage")&&picture.Image!=null);
  int originalWidth=picture.Image.Width;
  firstTab.PerformClick();
  File.Copy("Assets/test-fixtures/ocr/中文图片.png",editedImage,true);
  ((Button)tabs.Controls[2].Controls[0]).PerformClick();
  Wait(()=>!(bool)Get(w,"loadingPage")&&picture.Image!=null);
  Check(picture.Image.Width!=originalWidth&&(string)Call(w,"ContentToCopy")==full,"switching to a changed file loads its new image and OCR");
  ((Button)tabs.Controls[2].Controls[1]).PerformClick();
  string text=Path.Combine(temp,"plain.txt");File.WriteAllText(text,"plain 67890");Call(w,"LoadFile",text);Check((string)Call(w,"ContentToCopy")=="plain 67890"&&copy.Text=="复制内容","Source text keeps normal copy behavior");Wait(()=>!(bool)Get(w,"loadingPage"));
  Check(tabs.Controls.Count==2&&Get(w,"activeImageTab")==null,"opening a document leaves image tabs available");
  popupPicture.ClearSelection();Check((string)textToCopy.Invoke(popup,null)==full,"Preview text remains its own snapshot after source file changes");
  using(var source=new Bitmap(13,7)){
   source.SetPixel(0,0,Color.Red);
   Call(w,"AddClipImage",new Bitmap(source),"截图");
  }
  Check(tabs.Controls.Count==3&&picture.Image.Width==13,"completed screenshot opens its own tab without a thumbnail click");
  var firstShot=(Button)tabs.Controls[2].Controls[0];
  Check(firstShot.Text==ScreenshotName(w)&&firstShot.BackColor==Color.Black,"first screenshot uses its capture time and is selected");
  w.Hide();
  Call(w,"AddClipImage",new Bitmap(17,9),"截图");
  Check(!w.Visible&&tabs.Controls.Count==4,"background screenshot opens a tab without showing the main window");
  Call(w,"ShowFromTray");
  var secondShot=(Button)tabs.Controls[3].Controls[0];
  Check(secondShot.Text==ScreenshotName(w)&&secondShot.BackColor==Color.Black&&picture.Image.Width==17,"second screenshot uses its own capture time and is selected when the window returns");
  Call(w,"ProcessCmdKey",new Message(),Keys.Control|Keys.W);
  Check(tabs.Controls.Count==3&&picture.Image.Width==13,"closing the second screenshot switches back to the first");
  Call(w,"ClearClipImages");
  object[] previousTab={new Message(),Keys.Control|Keys.Shift|Keys.Tab};
  Call(w,"ProcessCmdKey",previousTab);
  Wait(()=>!(bool)Get(w,"loadingPage")&&picture.Image!=null);
  Check(picture.Image.Width!=13,"keyboard shortcut switches to the previous tab");
  ((Button)tabs.Controls[2].Controls[0]).PerformClick();
  Check(picture.Image.Width==13&&((Bitmap)picture.Image).GetPixel(0,0).ToArgb()==Color.Red.ToArgb(),"clearing clipboard history leaves the opened tab usable");
  Call(w,"ProcessCmdKey",new Message(),Keys.Control|Keys.W);
  Check(tabs.Controls.Count==2&&Get(w,"activeImageTab")!=null,"closing the active tab selects its neighbor");
  ((Button)tabs.Controls[0].Controls[1]).PerformClick();
  ((Button)tabs.Controls[0].Controls[1]).PerformClick();
  Check(!tabs.Visible&&tabs.Controls.Count==0&&picture.Image==null,"closing the last tab restores the empty view");
  w.Close();
 }Console.WriteLine("PASS: real offline image OCR, Chinese/English/digits, direct and reverse selection, whole-text action, reset drag mode, resize, blank image and stale-content isolation.");return 0;}catch(Exception e){Console.Error.WriteLine(e);return 1;}finally{try{Directory.Delete(temp,true);}catch(IOException){}catch(UnauthorizedAccessException){}}}
}
