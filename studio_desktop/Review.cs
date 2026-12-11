using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Security;
using System.Text;

namespace StudioDesktop
{
    public sealed class ReviewData
    {
        internal ReviewData(List<RollRow> rows, List<HeldFrame> holds)
        {
            Rows = rows.AsReadOnly();
            Holds = holds.AsReadOnly();
        }

        public ReadOnlyCollection<RollRow> Rows { get; private set; }
        public ReadOnlyCollection<HeldFrame> Holds { get; private set; }
    }

    public sealed class RollRow
    {
        internal RollRow(string roll, List<string> frames) { Roll = roll; Frames = frames.AsReadOnly(); }
        // Keep the exact positive integer digits; Python ints need not fit a CLR int.
        public string Roll { get; private set; }
        public ReadOnlyCollection<string> Frames { get; private set; }
    }

    public sealed class HeldFrame
    {
        internal HeldFrame(string id, string reason) { Id = id; Reason = reason; }
        public string Id { get; private set; }
        public string Reason { get; private set; }
    }

    public sealed class ReviewInputException : Exception
    {
        internal ReviewInputException(string message) : base(message) { }
    }

    public static class ReviewParser
    {
        public const int MaxBytes = 256 * 1024;
        public const int MaxRows = 500;
        public const int MaxFrames = 2000;
        public const int MaxTextLength = 256;

        // Works with a non-seekable stream and never buffers more than MaxBytes + 1 input bytes.
        public static ReviewData Read(Stream input)
        {
            if (input == null) throw new ArgumentNullException("input");
            var bytes = new byte[MaxBytes + 1];
            int total = 0;
            while (total < bytes.Length)
            {
                int n = input.Read(bytes, total, bytes.Length - total);
                if (n == 0) break;
                total += n;
            }
            if (total > MaxBytes) throw new ReviewInputException("File exceeds the 256 KiB limit.");

            string json;
            try { json = new UTF8Encoding(false, true).GetString(bytes, 0, total); }
            catch (DecoderFallbackException) { throw new ReviewInputException("File is not valid UTF-8."); }
            return new Reader(json).ReadReview();
        }

        // Only the fixed review schema is accepted. There is no unbounded recursive JSON tree,
        // type coercion, last-key-wins behavior, or object deserialization.
        private sealed class Reader
        {
            private readonly string text;
            private int position;
            private readonly HashSet<string> ids = new HashSet<string>(StringComparer.Ordinal);

            public Reader(string json)
            {
                text = json;
                if (text.Length != 0 && text[0] == '\uFEFF') position++;
            }

            public ReviewData ReadReview()
            {
                var rows = new List<RollRow>();
                var holds = new List<HeldFrame>();
                var seenRolls = new HashSet<string>(StringComparer.Ordinal);
                var keys = ReadObject(key =>
                {
                    switch (key)
                    {
                        case "rows":
                            ReadArray(() =>
                            {
                                if (rows.Count == MaxRows) throw new ReviewInputException("Too many roll rows.");
                                var row = ReadRow();
                                if (!seenRolls.Add(row.Roll)) throw new ReviewInputException("Duplicate roll number.");
                                rows.Add(row);
                            });
                            break;
                        case "holds": ReadArray(() => holds.Add(ReadHold())); break;
                        default: throw Invalid();
                    }
                });
                SkipWhitespace();
                if (keys != 2 || position != text.Length) throw Invalid();
                return new ReviewData(rows, holds);
            }

            private RollRow ReadRow()
            {
                string roll = null;
                var frames = new List<string>();
                if (ReadObject(key =>
                {
                    switch (key)
                    {
                        case "roll": roll = ReadRoll(); break;
                        case "frames": ReadArray(() => frames.Add(ReadId())); break;
                        default: throw Invalid();
                    }
                }) != 2) throw Invalid();
                return new RollRow(roll, frames);
            }

            private HeldFrame ReadHold()
            {
                string id = null, reason = null;
                if (ReadObject(key =>
                {
                    switch (key)
                    {
                        case "id": id = ReadId(); break;
                        case "reason": reason = ReadNonblank(); break;
                        default: throw Invalid();
                    }
                }) != 2) throw Invalid();
                return new HeldFrame(id, reason);
            }

            private string ReadRoll()
            {
                SkipWhitespace();
                int begin = position;
                if (position == text.Length || text[position] < '1' || text[position] > '9') throw Invalid();
                do { position++; }
                while (position < text.Length && text[position] >= '0' && text[position] <= '9');
                if (position - begin > MaxTextLength) throw new ReviewInputException("A roll number is too long.");
                return text.Substring(begin, position - begin);
            }

            private string ReadId()
            {
                string id = ReadNonblank();
                if (ids.Contains(id)) throw new ReviewInputException("Duplicate frame ID across roll rows and holds.");
                if (ids.Count == MaxFrames) throw new ReviewInputException("Too many assigned and held frames.");
                ids.Add(id);
                return id;
            }

            private string ReadNonblank()
            {
                string value = ReadString();
                if (string.IsNullOrWhiteSpace(value)) throw Invalid();
                return value;
            }

            private int ReadObject(Action<string> readProperty)
            {
                Require('{');
                var keys = new HashSet<string>(StringComparer.Ordinal);
                if (Take('}')) return 0;
                do
                {
                    string key = ReadString();
                    if (!keys.Add(key)) throw new ReviewInputException("Duplicate JSON property.");
                    Require(':');
                    readProperty(key);
                } while (Take(','));
                Require('}');
                return keys.Count;
            }

            private void ReadArray(Action readItem)
            {
                Require('[');
                if (Take(']')) return;
                do { readItem(); } while (Take(','));
                Require(']');
            }

            private string ReadString()
            {
                Require('"');
                var value = new StringBuilder();
                while (position < text.Length)
                {
                    char c = text[position++];
                    if (c == '"')
                    {
                        for (int i = 0; i < value.Length; i++)
                        {
                            if (char.IsHighSurrogate(value[i]))
                            {
                                if (++i == value.Length || !char.IsLowSurrogate(value[i])) throw Invalid();
                            }
                            else if (char.IsLowSurrogate(value[i])) throw Invalid();
                        }
                        return value.ToString();
                    }
                    if (c < ' ') throw Invalid();
                    if (c == '\\') c = ReadEscape();
                    if (value.Length == MaxTextLength) throw new ReviewInputException("A JSON string is too long.");
                    value.Append(c);
                }
                throw Invalid();
            }

            private char ReadEscape()
            {
                if (position == text.Length) throw Invalid();
                char c = text[position++];
                switch (c)
                {
                    case '"': case '\\': case '/': return c;
                    case 'b': return '\b';
                    case 'f': return '\f';
                    case 'n': return '\n';
                    case 'r': return '\r';
                    case 't': return '\t';
                    case 'u':
                        int code = 0;
                        for (int i = 0; i < 4; i++)
                        {
                            if (position == text.Length) throw Invalid();
                            char digit = text[position++];
                            int hex;
                            if (digit >= '0' && digit <= '9') hex = digit - '0';
                            else if (digit >= 'a' && digit <= 'f') hex = digit - 'a' + 10;
                            else if (digit >= 'A' && digit <= 'F') hex = digit - 'A' + 10;
                            else throw Invalid();
                            code = (code << 4) | hex;
                        }
                        return (char)code;
                    default: throw Invalid();
                }
            }

            private bool Take(char c)
            {
                SkipWhitespace();
                if (position == text.Length || text[position] != c) return false;
                position++;
                return true;
            }

            private void Require(char c) { if (!Take(c)) throw Invalid(); }

            private void SkipWhitespace()
            {
                while (position < text.Length)
                {
                    char c = text[position];
                    if (c != ' ' && c != '\t' && c != '\r' && c != '\n') break;
                    position++;
                }
            }

            private ReviewInputException Invalid()
            {
                return new ReviewInputException("Invalid review JSON or schema near character " + (position + 1) + ".");
            }
        }
    }

    public sealed class ReviewViewModel
    {
        public ReviewViewModel() { Status = "Open or drop one local synthetic review JSON file."; }
        public ReviewData Data { get; private set; }
        public string Status { get; private set; }

        public bool LoadFiles(string[] paths)
        {
            Data = null;
            if (paths == null || paths.Length != 1) return Fail("Choose exactly one synthetic review JSON file.");
            try
            {
                using (var input = LocalReviewFile.Open(paths[0])) Data = ReviewParser.Read(input);
                Status = string.Format("Synthetic review loaded: {0} roll row(s), {1} held frame(s).", Data.Rows.Count, Data.Holds.Count);
                return true;
            }
            catch (ReviewInputException e) { return Fail(e.Message); }
            catch (IOException) { return Fail("The local file could not be read."); }
            catch (UnauthorizedAccessException) { return Fail("The local file could not be read."); }
            catch (SecurityException) { return Fail("The local file could not be read."); }
            catch (ArgumentException) { return Fail("The file path is invalid."); }
            catch (NotSupportedException) { return Fail("The file path is invalid."); }
        }

        private bool Fail(string reason)
        {
            Data = null;
            Status = "Cannot open review: " + reason;
            return false;
        }
    }

    internal static class LocalReviewFile
    {
        private const string LocalOnly = "Choose one local .json file on a fixed drive, not a link, device, or network path.";
        private static readonly char[] InvalidNameChars = Path.GetInvalidFileNameChars();

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern uint QueryDosDeviceW(string deviceName, StringBuilder target, uint capacity);

        public static Stream Open(string path)
        {
            if (string.IsNullOrEmpty(path)) throw new ReviewInputException(LocalOnly);
            path = path.Replace('/', '\\');
            if (path.Length < 4 || path.Length >= 260 || !IsDriveLetter(path[0]) || path[1] != ':' || path[2] != '\\'
                || !path.EndsWith(".json", StringComparison.OrdinalIgnoreCase)) throw new ReviewInputException(LocalOnly);

            string root = path.Substring(0, 3);
            string[] parts = path.Substring(3).Split('\\');
            foreach (string part in parts)
            {
                if (part.Length == 0 || part.EndsWith(".", StringComparison.Ordinal) || part.EndsWith(" ", StringComparison.Ordinal)
                    || part.IndexOfAny(InvalidNameChars) >= 0 || IsDeviceName(part)) throw new ReviewInputException(LocalOnly);
            }

            // Inspect the drive mapping before any file access. Exclude remote and SUBST aliases.
            var target = new StringBuilder(1024);
            if (QueryDosDeviceW(root.Substring(0, 2), target, (uint)target.Capacity) == 0
                || !target.ToString().StartsWith(@"\Device\HarddiskVolume", StringComparison.OrdinalIgnoreCase)
                || new DriveInfo(root).DriveType != DriveType.Fixed) throw new ReviewInputException(LocalOnly);

            string current = root;
            for (int i = 0; i < parts.Length; i++)
            {
                current = Path.Combine(current, parts[i]);
                var attrs = File.GetAttributes(current);
                bool directory = (attrs & FileAttributes.Directory) != 0;
                if ((attrs & (FileAttributes.ReparsePoint | FileAttributes.Device | FileAttributes.Offline)) != 0
                    || directory != (i < parts.Length - 1)) throw new ReviewInputException(LocalOnly);
            }
            return new FileStream(current, FileMode.Open, FileAccess.Read, FileShare.Read);
        }

        private static bool IsDriveLetter(char c) { return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'); }

        private static bool IsDeviceName(string part)
        {
            string name = part.Split('.')[0].TrimEnd(' ').ToUpperInvariant();
            return name == "CON" || name == "PRN" || name == "AUX" || name == "NUL" || name == "CONIN$" || name == "CONOUT$"
                || name == "CLOCK$" || (name.Length == 4 && (name.StartsWith("COM", StringComparison.Ordinal) || name.StartsWith("LPT", StringComparison.Ordinal))
                    && "0123456789\u00B9\u00B2\u00B3".IndexOf(name[3]) >= 0);
        }
    }
}
