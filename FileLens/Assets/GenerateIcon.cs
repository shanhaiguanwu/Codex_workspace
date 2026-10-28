using System;
using System.IO;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
class GenerateIcon {
 static void Main() {
  int[] sizes = {16, 20, 24, 32, 48, 64, 128, 256};
  byte[][] images = new byte[sizes.Length][];
  for (int i = 0; i < sizes.Length; i++) {
   using (var bitmap = new Bitmap(sizes[i], sizes[i])) {
    using (var g = Graphics.FromImage(bitmap)) {
     g.Clear(Color.Transparent); g.SmoothingMode = SmoothingMode.AntiAlias; g.ScaleTransform(sizes[i]/64f, sizes[i]/64f);
     using (var page = new GraphicsPath()) {
      page.AddPolygon(new PointF[] {new PointF(10,5),new PointF(43,5),new PointF(53,15),new PointF(53,56),new PointF(10,56)});
      g.FillPath(Brushes.White,page);
      using (var pen = new Pen(Color.Black,4)) {pen.LineJoin=LineJoin.Round;g.DrawPath(pen,page);g.DrawLine(pen,20,6,20,55);g.DrawLine(pen,29,20,43,20);g.DrawLine(pen,29,29,41,29);}
     }
     g.FillEllipse(Brushes.White,32,33,24,24);
     using (var pen = new Pen(Color.Black,4)) {g.DrawEllipse(pen,34,35,19,19);pen.StartCap=LineCap.Round;pen.EndCap=LineCap.Round;g.DrawLine(pen,50,51,59,60);}
    }
    using (var memory = new MemoryStream()) {bitmap.Save(memory,ImageFormat.Png);images[i]=memory.ToArray();}
    if (sizes[i]==256) bitmap.Save("Assets/FileLens-icon.png",ImageFormat.Png);
   }
  }
  using(var writer = new BinaryWriter(File.Create("Assets/FileLens.ico"))) {
   writer.Write((ushort)0);writer.Write((ushort)1);writer.Write((ushort)sizes.Length);
   int offset=6+16*sizes.Length;
   for(int i=0;i<sizes.Length;i++) {writer.Write((byte)(sizes[i]==256?0:sizes[i]));writer.Write((byte)(sizes[i]==256?0:sizes[i]));writer.Write((byte)0);writer.Write((byte)0);writer.Write((ushort)1);writer.Write((ushort)32);writer.Write(images[i].Length);writer.Write(offset);offset+=images[i].Length;}
   foreach(var image in images) writer.Write(image);
  }
  using(var icon=new Icon("Assets/FileLens.ico",32,32)) {if(icon.Width!=32) throw new Exception("Invalid icon");}
  Console.WriteLine("Icon generated and validated: 8 sizes, 16 to 256 pixels.");
 }
}