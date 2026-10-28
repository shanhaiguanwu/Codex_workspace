using System;
using System.Drawing;
using System.Windows.Forms;
using System.Collections.Generic;
using FileLens;
class InputPicture : SelectablePictureBox {
 public void Drag(Point first, Point last) {
  OnMouseDown(new MouseEventArgs(MouseButtons.Left,1,first.X,first.Y,0));
  OnMouseMove(new MouseEventArgs(MouseButtons.Left,0,last.X,last.Y,0));
  OnMouseUp(new MouseEventArgs(MouseButtons.Left,1,last.X,last.Y,0));
 }
}
class SelectionTests {
 static void Check(bool value,string message) {if(!value)throw new Exception(message);}
 static object Span(string text,string before,int line,double x,double y) {
  return new Dictionary<string,object>{{"text",text},{"before",before},{"line",line},{"box",new object[]{x,y,.06,.08}}};
 }
 static Point Center(InputPicture picture,int index) {var box=picture.ScreenBox(picture.TextLayer[index]);return Point.Round(new PointF(box.Left+box.Width/2,box.Top+box.Height/2));}
 [STAThread] static void Main() {
  Application.EnableVisualStyles();
  using(var form=new Form()) using(var image=new Bitmap(1000,1000)) using(var picture=new InputPicture()) {
   form.StartPosition=FormStartPosition.Manual;form.Location=new Point(-3000,-3000);form.Size=new Size(1050,650);
   picture.Image=image;picture.SizeMode=PictureBoxSizeMode.Zoom;picture.Size=new Size(800,500);form.Controls.Add(picture);form.Show();Application.DoEvents();
   picture.SetTextLayer(new object[]{Span("A","",0,.2,.2),Span("😀"," ",0,.27,.2),Span("中","",0,.34,.2),Span("B","",1,.2,.4)});
   Check(picture.ImageBounds==new RectangleF(150,0,500,500),"Centered portrait image geometry");
   picture.Drag(Center(picture,1),Center(picture,2));Check(picture.SelectedText=="😀中","Forward partial Unicode selection");
   picture.Drag(Center(picture,2),Center(picture,1));Check(picture.SelectedText=="😀中","Reverse selection");
   picture.Drag(Center(picture,0),Center(picture,3));Check(picture.SelectedText=="A 😀中\r\nB","Cross-line selection preserves spaces");
   picture.Size=new Size(1000,400);Application.DoEvents();
   Check(picture.ImageBounds==new RectangleF(300,0,400,400),"Resize updates letterbox offsets");
   Check(picture.SelectedText=="A 😀中\r\nB","Resize preserves logical selection");
   picture.Drag(Center(picture,2),Center(picture,1));Check(picture.SelectedText=="😀中","Drag after resize uses new coordinates");
   using(var bitmap=new Bitmap(picture.Width,picture.Height))picture.DrawToBitmap(bitmap,new Rectangle(Point.Empty,picture.Size));
   picture.Drag(new Point(2,2),new Point(20,2));Check(!picture.HasSelection,"Dragging outside the image clears selection");
   picture.SelectAllText();Check(picture.SelectedText=="A 😀中\r\nB","Select all");
   picture.SetTextLayer(new object[]{Span("invalid","",-1,.2,.2)});Check(picture.TextLayer.Count==0,"Invalid line metadata rejected");
   picture.SetTextLayer(null);Check(!picture.HasSelection && picture.TextLayer.Count==0,"New page clears stale selection");
   form.Close();
  }
  Console.WriteLine("Selection checks passed: forward/reverse Unicode drag, cross-line spaces, resize geometry, painting, outside-image drag, select-all, invalid metadata, page reset.");
 }
}
