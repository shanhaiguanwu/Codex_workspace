using System;
using System.Text;
using FileLens;
class Tests {
 static void Check(bool ok, string message) { if (!ok) throw new Exception(message); }
 static void Main() {
  Check(Detector.Identify(Encoding.ASCII.GetBytes("%PDF-1.7"), true).Name == "PDF", "PDF");
  Check(Detector.Identify(new byte[]{0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a}, true).Name == "PNG", "PNG");
  Check(Detector.Identify(new byte[]{0x50,0x4b,0x03,0x04}, true).Name == "ZIP 容器", "ZIP");
  Check(Detector.Identify(Encoding.UTF8.GetBytes("中文 text"), true).Text, "UTF-8");
  Check(!Detector.Identify(new byte[]{0xff,0x00}, true).Text, "binary");
  Check(!Detector.Identify(Encoding.UTF8.GetBytes("text"), false).Text, "truncated");
  Check(Detector.Match(new Detection("PDF","application/pdf",false), ".jpg") == "不一致", "mismatch");
  Check(Detector.Match(new Detection("JPEG","image/jpeg",false), ".JPEG") == "一致", "match");
  var json = new System.Web.Script.Serialization.JavaScriptSerializer();
  var obj = json.Deserialize<System.Collections.Generic.Dictionary<string, object>>("{\"extensions\":[\"png\"]}");
  Check(Detector.MatchExtensions(obj["extensions"], "jpg") == "不一致", "Magika JSON mismatch");
  Check(Detector.MatchExtensions(obj["extensions"], "PNG") == "一致", "Magika JSON match");
  foreach (string text in new string[] { "# Markdown\n中文正文", "{\"key\":42}", "a,b\n1,2", "<html><body>预览</body></html>", "print('hello')" }) {
   Check(Detector.Identify(Encoding.UTF8.GetBytes(text), true).Text, "UTF-8 structured text");
  }
  Check(Detector.Identify(new byte[0], true).Name == "空文件", "empty file");
  Check(!Detector.Identify(new byte[]{0xff,0xfe,0x41,0x00}, true).Text, "UTF-16 remains unsupported");
  Console.WriteLine("Detector tests passed.");
 }
}