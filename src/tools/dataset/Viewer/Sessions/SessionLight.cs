using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;

namespace JassCardEye.Dataset.Viewer.Sessions;

internal enum LightCorrection { On, Off, Failed }

internal readonly record struct SessionLightFrame(int Index, bool Torch, LightCorrection Correction,
    double Red, double Green, double Blue)
{
    public string Describe()
    {
        var torch = Torch ? "torch · " : "";
        return Correction switch
        {
            LightCorrection.On => string.Create(CultureInfo.InvariantCulture,
                $"{torch}gains {Red:0.000} {Green:0.000} {Blue:0.000}"),
            LightCorrection.Off => $"{torch}colour correction off",
            _ => $"{torch}colour correction failed",
        };
    }
}

internal static class SessionLight
{
    public const string Header = "frame,torch,correction,red,green,blue";

    public static string PathBeside(string videoPath) => Path.ChangeExtension(videoPath, ".light.csv");

    public static IReadOnlyList<SessionLightFrame>? ReadBeside(string videoPath, int frameCount)
    {
        var path = PathBeside(videoPath);
        if (!File.Exists(path)) return null;
        using var reader = new StreamReader(path);
        var frames = Read(reader);
        if (frames.Count != frameCount)
            throw new FormatException($"the light log has {frames.Count} rows for {frameCount} frames of the recognition log.");
        return frames;
    }

    internal static IReadOnlyList<SessionLightFrame> Read(TextReader reader)
    {
        if (reader.ReadLine() != Header) throw new FormatException($"The light log does not start with the header {Header}.");
        var frames = new List<SessionLightFrame>();
        while (reader.ReadLine() is { } row)
        {
            if (row.Length == 0) continue;
            var line = frames.Count + 2;
            var fields = row.Split(',');
            if (fields.Length != 6) throw Invalid(line, "6 fields expected");
            if (!int.TryParse(fields[0], NumberStyles.None, CultureInfo.InvariantCulture, out var index) || index != frames.Count)
                throw Invalid(line, $"frame {frames.Count} expected - the rows count up from 0 without a gap");
            if (fields[1] is not ("0" or "1")) throw Invalid(line, "torch is 0 or 1");
            var correction = fields[2] switch
            {
                "on" => LightCorrection.On,
                "off" => LightCorrection.Off,
                "failed" => LightCorrection.Failed,
                _ => throw Invalid(line, "correction is on, off or failed"),
            };
            var gains = fields.Skip(3).Select(f =>
                double.TryParse(f, NumberStyles.Float, CultureInfo.InvariantCulture, out var gain) && double.IsFinite(gain) && gain > 0
                    ? gain
                    : throw Invalid(line, "a gain is a positive number")).ToArray();
            frames.Add(new(index, fields[1] == "1", correction, gains[0], gains[1], gains[2]));
        }
        return frames;
    }

    public static string Summary(IReadOnlyList<SessionLightFrame> frames)
    {
        var parts = new List<string> { $"torch on in {frames.Count(f => f.Torch)} of {frames.Count} frames" };
        var corrected = frames.Where(f => f.Correction == LightCorrection.On).ToList();
        if (corrected.Count > 0)
            parts.Add(string.Create(CultureInfo.InvariantCulture,
                $"gains red {corrected.Min(f => f.Red):0.000}-{corrected.Max(f => f.Red):0.000}, blue {corrected.Min(f => f.Blue):0.000}-{corrected.Max(f => f.Blue):0.000}"));
        var off = frames.Count(f => f.Correction == LightCorrection.Off);
        if (off > 0) parts.Add($"colour correction off in {off} of {frames.Count} frames");
        var failed = frames.Count(f => f.Correction == LightCorrection.Failed);
        if (failed > 0) parts.Add($"colour correction failed in {failed} of {frames.Count} frames");
        return string.Join(" · ", parts);
    }

    private static FormatException Invalid(int line, string reason) => new($"line {line} of the light log: {reason}.");
}
