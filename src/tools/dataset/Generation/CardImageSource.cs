using System.Collections.Concurrent;
using JassCardEye.Dataset.Cards;
using SkiaSharp;

namespace JassCardEye.Dataset.Generation;

/// <summary>
/// Loads the real card scans from <c>{root}/{deck}/{suit}/{rank}.jpg</c> (matches the layout of
/// data/cards/) and caches them as <see cref="SKImage"/>. Safe to share across threads: the cache is
/// concurrent and each entry is created exactly once, and an <see cref="SKImage"/> is immutable once
/// decoded.
/// </summary>
public sealed class CardImageSource(string cardsRoot, bool cameraNeutralPaper = false) : IDisposable
{
    // Corner radius as a fraction of the shorter image edge (≈ 4.6 mm at 57 mm card width).
    private const float CornerRadiusFraction = CardGeometry.CornerRadiusFraction;

    public const float PrintContrast = 0.3f;
    private const double PaperPercentile = 0.9;

    private readonly string _cardsRoot = cardsRoot;
    private readonly bool _cameraNeutralPaper = cameraNeutralPaper;
    private readonly ConcurrentDictionary<Card, Lazy<SKImage>> _cache = new();
    private readonly ConcurrentDictionary<Card, Lazy<PrintMap>> _prints = new();

    /// <summary>
    /// Decodes all 72 cards up front. Worth doing before parallel rendering: the scans are large, so
    /// decoding them inside the parallel loop would just make the threads queue up on the same files.
    /// Both decks are loaded even though a single image only ever uses one of them - a run covers
    /// both, and the alternative is every thread racing to decode the same file mid-run.
    /// </summary>
    public void Preload()
    {
        foreach (var card in JassDeck.Cards)
            Load(card);
    }

    public SKImage Load(Card card) =>
        // Lazy guarantees the factory runs once per card even under concurrent access.
        _cache.GetOrAdd(card, c => new Lazy<SKImage>(() => Decode(c))).Value;

    public PrintMap PrintOf(Card card) =>
        _prints.GetOrAdd(card, c => new Lazy<PrintMap>(() => MeasurePrint(Load(c)))).Value;

    private SKImage Decode(Card card)
    {
        string path = Path.Combine(
            _cardsRoot, card.Deck.ToToken(), card.Suit.ToToken(), card.Rank.ToToken() + ".jpg");
        if (!File.Exists(path))
            throw new FileNotFoundException($"Card image missing: {path}", path);

        using var data = SKData.Create(path);
        using var raw = SKImage.FromEncodedData(data)
            ?? throw new InvalidOperationException($"Card image could not be decoded: {path}");

        var paper = _cameraNeutralPaper ? ScanPaperWhite.Of(card.Deck).ToCameraNeutral() : (ChannelGains?)null;
        return RoundCorners(raw, paper);
    }

    // Rounds the corners by drawing the image into a rounded-rectangle mask. The corners thus become
    // transparent – when warped later they reveal the card underneath.
    private static SKImage RoundCorners(SKImage source, ChannelGains? paper)
    {
        var info = new SKImageInfo(source.Width, source.Height, SKColorType.Rgba8888, SKAlphaType.Premul);
        using var surface = SKSurface.Create(info);
        var canvas = surface.Canvas;
        canvas.Clear(SKColors.Transparent);

        float radius = CornerRadiusFraction * MathF.Min(source.Width, source.Height);
        using var rrect = new SKRoundRect(new SKRect(0, 0, source.Width, source.Height), radius, radius);
        canvas.ClipRoundRect(rrect, antialias: true);
        if (paper is { } gains)
        {
            using var neutral = new SKPaint { ColorFilter = Gains(gains) };
            canvas.DrawImage(source, 0, 0, SKSamplingOptions.Default, neutral);
        }
        else
        {
            canvas.DrawImage(source, 0, 0);
        }

        return surface.Snapshot();
    }

    private static SKColorFilter Gains(ChannelGains gains) => SKColorFilter.CreateColorMatrix(
    [
        gains.Red, 0, 0, 0, 0,
        0, gains.Green, 0, 0, 0,
        0, 0, gains.Blue, 0, 0,
        0, 0, 0, 1, 0,
    ]);

    private static PrintMap MeasurePrint(SKImage image)
    {
        using var bitmap = SKBitmap.FromImage(image);
        int width = bitmap.Width, height = bitmap.Height;
        var pixels = bitmap.GetPixelSpan();

        var histograms = new int[3, 256];
        int opaque = 0;
        for (int p = 0; p < width * height; p++)
        {
            if (pixels[p * 4 + 3] != 255) continue;
            opaque++;
            for (int c = 0; c < 3; c++)
                histograms[c, pixels[p * 4 + c]]++;
        }
        var paper = new int[3];
        for (int c = 0; c < 3; c++)
        {
            int below = 0, level = 0;
            while (level < 255 && below + histograms[c, level] < PaperPercentile * opaque)
                below += histograms[c, level++];
            paper[c] = level;
        }
        float limit = PrintContrast * paper.Max();

        var printed = new int[PrintMap.Across * PrintMap.Along];
        var counted = new int[PrintMap.Across * PrintMap.Along];
        for (int y = 0; y < height; y++)
        {
            int row = Math.Min(PrintMap.Along - 1, y * PrintMap.Along / height) * PrintMap.Across;
            for (int x = 0; x < width; x++)
            {
                int cell = row + Math.Min(PrintMap.Across - 1, x * PrintMap.Across / width);
                int p = (y * width + x) * 4;
                counted[cell]++;
                if (pixels[p + 3] != 255) continue;
                if (Math.Abs(pixels[p] - paper[0]) >= limit
                    || Math.Abs(pixels[p + 1] - paper[1]) >= limit
                    || Math.Abs(pixels[p + 2] - paper[2]) >= limit)
                    printed[cell]++;
            }
        }
        return new PrintMap(printed.Select((count, cell) => (float)count / Math.Max(1, counted[cell])).ToArray());
    }

    public void Dispose()
    {
        foreach (var entry in _cache.Values)
            if (entry.IsValueCreated)
                entry.Value.Dispose();
        _cache.Clear();
    }
}
