using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using FileLens;
class TextLayoutTests {
 static void Check(bool ok,string message) {if(!ok)throw new Exception(message);}
 [STAThread] static void Main() {
  Application.EnableVisualStyles();
  using(var window=new MainWindow(null)) {
   window.StartPosition=FormStartPosition.Manual;window.Location=new Point(-3000,-3000);window.Show();Application.DoEvents();
   var preview=(RichTextBox)typeof(MainWindow).GetField("preview",BindingFlags.Instance|BindingFlags.NonPublic).GetValue(window);
   var set=typeof(MainWindow).GetMethod("SetPreviewText",BindingFlags.Instance|BindingFlags.NonPublic);
   var copy=typeof(MainWindow).GetMethod("ContentToCopy",BindingFlags.Instance|BindingFlags.NonPublic);
   string body="";for(int i=0;i<40;i++)body+="正文跟随窗口宽度自动换行，不修改复制出来的原始文字。 Long text wraps automatically. ";
   set.Invoke(window,new object[]{body,false});window.Width=800;Application.DoEvents();
   int narrow=preview.GetLineFromCharIndex(preview.TextLength-1);
   Check(preview.WordWrap && preview.ScrollBars==RichTextBoxScrollBars.Vertical,"Prose wraps without horizontal scrollbar");
   Check(narrow>5,"Long paragraph must wrap on screen");
   Check((string)copy.Invoke(window,null)==body,"Soft wrapping does not insert copied line breaks");
   window.Width=1440;Application.DoEvents();
   int wide=preview.GetLineFromCharIndex(preview.TextLength-1);
   Check(wide<narrow,"Widening the window reflows prose");
   Check(preview.Text==body,"Resize does not rewrite content");
   string table="名称\t数量\t状态\r\n较长的项目名称\t25\t完成\r\n短名\t7\t待处理";
   set.Invoke(window,new object[]{table,false});Application.DoEvents();
   int header=preview.GetPositionFromCharIndex(preview.Text.IndexOf("数量")).X;
   int row1=preview.GetPositionFromCharIndex(preview.Text.IndexOf("25")).X;
   int row2=preview.GetPositionFromCharIndex(preview.Text.IndexOf("7")).X;
   Check(Math.Abs(header-row1)<=1 && Math.Abs(header-row2)<=1,"Tabular columns align despite different cell lengths");
   Check(preview.SelectionAlignment==HorizontalAlignment.Left,"Paragraphs align left");
   string hex="00000000  "+new string('A',250);
   set.Invoke(window,new object[]{hex,true});Application.DoEvents();
   Check(!preview.WordWrap && preview.ScrollBars==RichTextBoxScrollBars.Both,"Hex keeps fixed columns and horizontal scrolling");
   Check(preview.GetLineFromCharIndex(preview.TextLength-1)==0,"Hex row must not wrap");
   set.Invoke(window,new object[]{body,false});Application.DoEvents();
   Check(preview.WordWrap && preview.Font.Name.Contains("YaHei"),"Switching from hex restores reading layout");
   window.Close();
  }
  Console.WriteLine("Text layout checks passed: responsive soft wrap, unchanged copy content, left alignment, tab columns, hex isolation, layout reset.");
 }
}
