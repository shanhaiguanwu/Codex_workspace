using System;
using FileLens;

class PathEncodingTests {
 static int Main(string[] args) {
  if(args.Length!=3) { Console.Error.WriteLine("Usage: PathEncodingTests.exe <python> <worker.py> <PDF>"); return 2; }
  try {
   var result=LocalPreviewWorker.ReadPage(args[0],args[1],args[2],0);
   if(result.ContainsKey("error")) {
    Console.Error.WriteLine("FAIL: "+result["error"]+" "+(result.ContainsKey("detail")?result["detail"]:""));
    return 1;
   }
   if(!result.ContainsKey("preview")||String.IsNullOrEmpty(Convert.ToString(result["preview"]))) {
    Console.Error.WriteLine("FAIL: the worker returned no PDF preview");
    return 1;
   }
   Console.WriteLine("PASS: Chinese path with non-UTF8 inherited environment");
   return 0;
  } catch(Exception e) { Console.Error.WriteLine(e); return 1; }
 }
}
