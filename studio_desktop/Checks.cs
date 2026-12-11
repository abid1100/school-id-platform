using System;
using System.IO;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

namespace StudioDesktop
{
    internal static class Checks
    {
        private const string Empty = "{\"rows\":[],\"holds\":[]}";

        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                if (args.Length == 1 && args[0] == "--self-test") SelfTest();
                else if (args.Length == 3 && args[0] == "--wpf-smoke") Smoke(args[1], args[2]);
                else
                {
                    Console.Error.WriteLine("Usage: StudioReview.Checks.exe --self-test | --wpf-smoke <synthetic-example.json> <corrupt.json>");
                    return 2;
                }
                return 0;
            }
            catch (Exception e)
            {
                Console.Error.WriteLine(e);
                return 1;
            }
        }

        private static void Require(bool condition, string label)
        {
            if (!condition) throw new InvalidOperationException(label);
        }

        private static ReviewData Parse(string json)
        {
            using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(json)))
                return ReviewParser.Read(stream);
        }

        private static void Reject(Action action, string label)
        {
            try { action(); }
            catch (ReviewInputException) { return; }
            throw new InvalidOperationException("Accepted " + label);
        }

        private static void SelfTest()
        {
            var blank = Parse(Empty);
            Require(blank.Rows.Count == 0 && blank.Holds.Count == 0, "empty review");
            var review = Parse("\uFEFF {\"holds\":[{\"reason\":\"outside_window\",\"id\":\"file:///C:/opaque\"}],"
                + "\"r\\u006Fws\":[{\"frames\":[\"..\\\\x\",\"name.png\",\"\\uD83D\\uDE80\",\"NAME.png\"],\"roll\":4294967296},"
                + "{\"roll\":1,\"frames\":[]}]}");
            Require(review.Rows[0].Roll == "4294967296" && review.Rows[1].Roll == "1", "roll order and positive integer precision");
            Require(review.Rows[0].Frames[0] == "..\\x" && review.Rows[0].Frames[1] == "name.png"
                && review.Rows[0].Frames[2] == "\U0001F680" && review.Rows[0].Frames[3] == "NAME.png"
                && review.Rows[1].Frames.Count == 0, "literal frame IDs, order and empty row");
            Require(review.Holds[0].Id == "file:///C:/opaque" && review.Holds[0].Reason == "outside_window", "opaque held ID and reason");

            var invalid = new[]
            {
                "", "{", "[]", "null", Empty + "{}", Empty + "\u00A0", "{\"rows\":[]}", "{\"holds\":[]}",
                "{\"rows\":null,\"holds\":[]}", "{\"rows\":[],\"holds\":{}}", "{\"rows\":[],\"holds\":[],}",
                "{\"rows\":[],\"holds\":[],\"name\":\"extra\"}", "{\"rows\":[],\"r\\u006fws\":[],\"holds\":[]}",
                "{rows:[],holds:[]}", "{'rows':[],'holds':[]}", "/* no */" + Empty,
                Rows("null"), Rows("{\"roll\":1}"), Rows("{\"frames\":[]}"),
                Rows("{\"roll\":1,\"frames\":[],\"extra\":0}"), Rows("{\"roll\":1,\"roll\":2,\"frames\":[]}"),
                Rows(Row("0", "")), Rows(Row("-1", "")), Rows(Row("true", "")), Rows(Row("1.0", "")),
                Rows(Row("1e0", "")), Rows(Row("01", "")), Rows(Row("+1", "")), Rows(Row("\"1\"", "")),
                Rows(Row("1", "") + "," + Row("1", "")), Rows(Row("1", "false")), Rows(Row("1", "\" \\t\"")),
                Rows(Row("1", "\"\\q\"")), Rows(Row("1", "\"a\nb\"")), Rows(Row("1", "\"\\uD800\"")),
                Rows(Row("1", "\"\\uDC00\"")), Rows(Row("1", "\"\\u00ZZ\"")), Rows(Row("1", "\"A\",")),
                Rows(Row("1", "\"A\",\"\\u0041\"")), Rows(Row("1", "\"A\"") + "," + Row("2", "\"A\"")),
                "{\"rows\":[" + Row("1", "\"A\"") + "],\"holds\":[" + Hold("A") + "]}",
                Holds(Hold("A") + "," + Hold("A")), Holds("{\"id\":\"A\",\"reason\":\"\"}"),
                Holds("{\"id\":\"A\"}"), Holds("{\"id\":123,\"reason\":\"outside_window\"}"),
                Holds("{\"id\":\"A\",\"reason\":true}"), Holds("{\"id\":\"A\",\"reason\":\"x\",\"id\":\"B\"}")
            };
            for (int i = 0; i < invalid.Length; i++)
            {
                string json = invalid[i];
                Reject(() => Parse(json), "invalid JSON/schema case " + i);
            }

            using (var corrupt = new MemoryStream(new byte[] { 0x7B, 0xC0, 0xAF, 0x7D }))
                Reject(() => ReviewParser.Read(corrupt), "invalid UTF-8");
            using (var utf16 = new MemoryStream(Encoding.Unicode.GetBytes(Empty)))
                Reject(() => ReviewParser.Read(utf16), "UTF-16");
            string padded = Empty.PadRight(ReviewParser.MaxBytes);
            Require(Parse(padded).Rows.Count == 0, "exact byte limit");
            Reject(() => Parse(padded + " "), "oversized input");
            Require(Parse(Rows(Row("1", "\"" + new string('X', ReviewParser.MaxTextLength) + "\""))).Rows.Count == 1, "exact text limit");
            Reject(() => Parse(Rows(Row("1", "\"" + new string('X', ReviewParser.MaxTextLength + 1) + "\""))), "oversized frame ID");
            Reject(() => Parse(Rows(Row(new string('1', ReviewParser.MaxTextLength + 1), ""))), "oversized roll token");

            var parts = new string[ReviewParser.MaxRows + 1];
            for (int i = 0; i < parts.Length; i++) parts[i] = Row((i + 1).ToString(System.Globalization.CultureInfo.InvariantCulture), "");
            Require(Parse(Rows(string.Join(",", parts, 0, parts.Length - 1))).Rows.Count == ReviewParser.MaxRows, "exact row limit");
            Reject(() => Parse(Rows(string.Join(",", parts))), "too many rows");

            parts = new string[ReviewParser.MaxFrames];
            for (int i = 0; i < parts.Length; i++) parts[i] = "\"F" + i.ToString(System.Globalization.CultureInfo.InvariantCulture) + "\"";
            string maxRows = "{\"rows\":[" + Row("1", string.Join(",", parts)) + "],\"holds\":[";
            Require(Parse(maxRows + "]}").Rows[0].Frames.Count == ReviewParser.MaxFrames, "exact frame limit");
            Reject(() => Parse(maxRows + Hold("over-limit") + "]}"), "too many combined assigned and held frames");

            var vm = new ReviewViewModel();
            foreach (string path in new[] { @"\\host\share\example.json", @"\\?\C:\example.json", "https://host/example.json", "relative.json", @"C:\example.json:stream.json", @"C:\NUL.json" })
                Require(!vm.LoadFiles(new[] { path }) && vm.Data == null && vm.Status.Contains("local .json"), "rejected unsafe file location");
            Require(!vm.LoadFiles(new string[0]) && vm.Data == null, "no file selection");
            Console.WriteLine("PASS self-test: strict JSON/schema, ordering, duplicates, UTF-8, bounds and local path rejection.");
        }

        private static string Row(string roll, string frames) { return "{\"roll\":" + roll + ",\"frames\":[" + frames + "]}"; }
        private static string Rows(string rows) { return "{\"rows\":[" + rows + "],\"holds\":[]}"; }
        private static string Hold(string id) { return "{\"id\":\"" + id + "\",\"reason\":\"uncertain_boundary\"}"; }
        private static string Holds(string holds) { return "{\"rows\":[],\"holds\":[" + holds + "]}"; }

        private static void Smoke(string example, string corrupt)
        {
            var window = new ReviewWindow();
            try
            {
                var interop = new WindowInteropHelper(window);
                Require(window.AllowDrop && interop.Handle == IntPtr.Zero && !window.IsVisible, "drops enabled; no desktop window");
                var rolls = (StackPanel)window.FindName("RollRows");
                var holds = (StackPanel)window.FindName("HeldFrames");
                var status = (TextBlock)window.FindName("ReviewStatus");
                Require(((Button)window.FindName("OpenReview")).Content.ToString().StartsWith("Open File", StringComparison.Ordinal), "Open File button");
                Require(window.LoadDroppedData(new DataObject(DataFormats.FileDrop, new[] { example })), "load actual file-drop example: " + status.Text);
                Require(rolls.Children.Count == 3 && holds.Children.Count == 2, "three rendered rolls and two rendered holds");
                var row = (StackPanel)((Border)rolls.Children[0]).Child;
                var frames = (WrapPanel)row.Children[1];
                Require(((TextBlock)row.Children[0]).Text == "Roll 1" && frames.Children.Count == 2
                    && ((TextBlock)((Border)frames.Children[0]).Child).Text == "A"
                    && ((TextBlock)((Border)frames.Children[1]).Child).Text == "B", "A and B in shared horizontal frame panel");
                row = (StackPanel)((Border)rolls.Children[2]).Child;
                Require(((TextBlock)row.Children[0]).Text == "Roll 3" && ((TextBlock)row.Children[1]).Text == "No assigned frames", "rendered empty roll");
                var hold = (StackPanel)((Border)holds.Children[0]).Child;
                Require(((TextBlock)hold.Children[0]).Text == "C" && ((TextBlock)hold.Children[1]).Text == "uncertain_boundary", "boundary hold text");
                hold = (StackPanel)((Border)holds.Children[1]).Child;
                Require(((TextBlock)hold.Children[0]).Text == "E" && ((TextBlock)hold.Children[1]).Text == "outside_window", "outside hold text");
                Require(!window.LoadFiles(new[] { corrupt }) && rolls.Children.Count == 0 && holds.Children.Count == 0
                    && status.Text.StartsWith("Cannot open review:", StringComparison.Ordinal), "corrupt load clears all rendered data");
                Require(window.LoadFiles(new[] { example }) && rolls.Children.Count == 3, "recover after corrupt load");
                Require(!window.LoadDroppedData(new DataObject(DataFormats.FileDrop, new[] { example, corrupt }))
                    && rolls.Children.Count == 0 && holds.Children.Count == 0, "multiple dropped files clear all rendered data");
                Require(window.LoadFiles(new[] { example }), "reload before non-file drop");
                Require(!window.LoadDroppedData(new DataObject(DataFormats.Text, example))
                    && rolls.Children.Count == 0 && holds.Children.Count == 0, "text drop does not open a file and clears rendered data");
                Require(window.LoadFiles(new[] { example }), "reload before missing file");
                Require(!window.LoadFiles(new[] { corrupt + ".missing.json" }) && rolls.Children.Count == 0 && holds.Children.Count == 0,
                    "missing file clears all rendered data");
                Require(window.LoadFiles(new[] { example }), "reload for layout");
                var layout = (FrameworkElement)window.Content;
                layout.Measure(new Size(900, 650));
                layout.Arrange(new Rect(0, 0, 900, 650));
                var arrangedRow = (StackPanel)((Border)rolls.Children[0]).Child;
                var arrangedFrames = (WrapPanel)arrangedRow.Children[1];
                Vector a = VisualTreeHelper.GetOffset(arrangedFrames.Children[0]);
                Vector b = VisualTreeHelper.GetOffset(arrangedFrames.Children[1]);
                Require(a.X < b.X && a.Y == b.Y, "A and B laid out side by side");
                Require(interop.Handle == IntPtr.Zero && !window.IsVisible, "layout did not create a desktop window");
                Console.WriteLine("PASS STA WPF smoke: loaded fixture into actual controls, checked layout and stale-state recovery; no HWND.");
            }
            finally { window.Close(); }
        }
    }
}
