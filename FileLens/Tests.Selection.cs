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
   // PDF/OCR storage order can walk a cell or column before returning to the next cell.
   picture.SetTextLayer(new object[]{Span("A","",0,.1,.2),Span("C","",1,.1,.32),Span("B","",2,.6,.2),Span("D","",3,.6,.32),Span("E","",4,.1,.5)});
   picture.Drag(Center(picture,0),Center(picture,2));Check(picture.SelectedText=="A\tB","Same visual row excludes intervening stored rows");
   picture.Drag(Center(picture,2),Center(picture,0));Check(picture.SelectedText=="A\tB","Reverse row selection uses visual order");
   picture.Drag(Center(picture,0),Center(picture,1));Check(picture.SelectedText=="A\r\nC","Multiline left cell excludes adjacent column");
   Check(picture.SelectionBounds.Right==picture.ScreenBox(picture.TextLayer[1]).Right,"Selection bounds exclude adjacent column");
   picture.Drag(Center(picture,3),Center(picture,2));Check(picture.SelectedText=="B\r\nD","Reverse multiline right cell excludes adjacent column");
   picture.Drag(Center(picture,0),Center(picture,3));Check(picture.SelectedText=="A\tB\r\nC\tD","Deliberate cross-column drag includes both columns in row order");
   using(var bitmap=new Bitmap(picture.Width,picture.Height)) {
    using(var graphics=Graphics.FromImage(image))graphics.Clear(Color.White);
    picture.DrawToBitmap(bitmap,new Rectangle(Point.Empty,picture.Size));
    var a=picture.ScreenBox(picture.TextLayer[0]);var b=picture.ScreenBox(picture.TextLayer[2]);
    Check(bitmap.GetPixel((int)((a.Right+b.Left)/2),(int)(a.Top+a.Height/2)).ToArgb()==Color.White.ToArgb(),"Highlight does not bridge the gap between table cells");
   }
   picture.SelectAllText();Check(picture.SelectedText==picture.SearchableText,"Select all clears spatial filtering");
   Check(picture.SelectTextRange(picture.SearchableText.IndexOf("B"),1)&&picture.SelectedText=="B","Search clears spatial filtering");
   picture.SetTextLayer(new object[]{Span("A","",0,.1,.2),Span("a","",0,.17,.2),Span("B","",1,.6,.2),Span("C","",2,.1,.32),Span("c","",2,.17,.32),Span("D","",3,.6,.32)});
   picture.Drag(Center(picture,1),Center(picture,4));Check(picture.SelectedText=="a\r\nCc","Partial multiline cell preserves endpoint ranges");
   picture.Size=new Size(800,500);Application.DoEvents();
   picture.Drag(Center(picture,4),Center(picture,1));Check(picture.SelectedText=="a\r\nCc","Column filtering survives resize and reverse drag");
   var leftCell=new object[]{.09,.18,.18,.24};
   var rightCell=new object[]{.28,.18,.20,.24};
   var table=new object[]{Span("A","",0,.10,.20),Span("B","",0,.29,.20),Span("C","",1,.10,.32),Span("D","",1,.29,.32)};
   for(int i=0;i<table.Length;i++)((Dictionary<string,object>)table[i])["cell"]=i%2==0 ? leftCell : rightCell;
   picture.SetTextLayer(table);
   picture.Drag(Center(picture,0),Center(picture,2));Check(picture.SelectedText=="A\r\nC","Narrow bordered cells exclude their neighbors");
   var page=picture.ImageBounds;
   var padding=Point.Round(new PointF(page.Left+page.Width*.265f,page.Top+page.Height*.36f));
   picture.Drag(Center(picture,0),padding);Check(picture.SelectedText=="A\r\nC","Drag in cell padding stays in that cell");
   picture.Drag(Center(picture,0),Center(picture,1));Check(picture.SelectedText=="A\tB","Dragging into adjacent cell includes it");
   picture.SetTextLayer(new object[]{Span("A","",0,.10,.20),Span("a","",0,.20,.20),Span("B","",1,.35,.295)});
   var aligned=Point.Round(new PointF(page.Left+page.Width*.36f,page.Top+page.Height*.275f));
   picture.Drag(Center(picture,0),aligned);Check(picture.SelectedText=="Aa","Horizontal drag through blank space does not jump to nearby row");
   picture.SetTextLayer(new object[]{Span("invalid","",-1,.2,.2)});Check(picture.TextLayer.Count==0,"Invalid line metadata rejected");
   picture.SetTextLayer(null);Check(!picture.HasSelection && picture.TextLayer.Count==0,"New page clears stale selection");
   form.Close();
  }
  Console.WriteLine("Selection checks passed: Unicode, visual table rows, multiline columns, reverse/partial drag, cell highlight gaps, resize, search/select-all, invalid metadata and page reset.");
 }
}
