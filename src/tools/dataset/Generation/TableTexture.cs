using SkiaSharp;

namespace JassCardEye.Dataset.Generation;

/// <summary>
/// A seamlessly tileable pattern tile plus the world size of one tile and a rotation in the table
/// plane. The pattern is projected onto the table plane as a uniformly repeating texture and thus
/// gets the same perspective as the cards.
/// </summary>
public sealed record TablePattern(SKImage Tile, float WorldTileSize, float RotationDegrees);

/// <summary>
/// Generates uniformly repeating table patterns (Jass mat) as seamless tiles: solid colour, felt,
/// speckle, checker, tartan. The tiles have a card-appropriate world size – "the whole mat" with a
/// frame is never visible.
/// </summary>
public static class TableTexture
{
    /// <summary>Number of base styles.</summary>
    public const int StyleCount = 5;

    private const int TileSize = 256;
    private static readonly SKSamplingOptions Sampling = new(SKFilterMode.Linear, SKMipmapMode.Linear);

    /// <summary>Creates a pattern tile with its world size from a seed.</summary>
    public static TablePattern Create(int seed)
    {
        var rng = new Random(seed);
        float rotation = (float)(rng.NextDouble() * 360.0);
        return rng.Next(StyleCount) switch
        {
            0 => Plain(rng, rotation),
            1 => Felt(rng, rotation),
            2 => Speckle(rng, rotation),
            3 => Checker(rng, rotation),
            _ => Tartan(rng, rotation),
        };
    }

    public static TablePattern CreateWood(int seed)
    {
        var rng = new Random(seed);
        float rotation = (float)(rng.NextDouble() * 360.0);
        return VarnishedWood(rng, rotation);
    }

    /// <summary>Flat preview: the tile repeated side by side (for viewing only).</summary>
    public static SKImage RenderPreview(int size, int seed, int tilesAcross = 4, bool wood = false)
    {
        var pattern = wood ? CreateWood(seed) : Create(seed);
        try
        {
            var info = new SKImageInfo(size, size, SKColorType.Rgba8888, SKAlphaType.Premul);
            using var surface = SKSurface.Create(info);
            float px = (float)size / tilesAcross;
            // localMatrix maps texture space → device space: one tile (Tile.Width texels) = px pixels.
            var local = SKMatrix.CreateScale(px / pattern.Tile.Width, px / pattern.Tile.Height);
            using var shader = pattern.Tile.ToShader(
                SKShaderTileMode.Repeat, SKShaderTileMode.Repeat, Sampling, local);
            using var paint = new SKPaint { Shader = shader };
            surface.Canvas.DrawRect(0, 0, size, size, paint);
            return surface.Snapshot();
        }
        finally { pattern.Tile.Dispose(); }
    }

    // --- Styles (all seamlessly tileable) ---

    private static TablePattern Plain(Random rng, float rotation) =>
        new(RenderTile(canvas => canvas.Clear(RandomClothColor(rng))), 1.0f, rotation);

    private static TablePattern Felt(Random rng, float rotation)
    {
        var baseColor = RandomClothColor(rng);
        var tile = RenderTile(canvas =>
        {
            canvas.Clear(baseColor);
            // Fine grain: random dots – tile seamlessly since there is no large-scale structure.
            using var paint = new SKPaint();
            for (int i = 0; i < 1500; i++)
            {
                float shade = rng.NextDouble() < 0.5 ? 0.75f : 1.3f;
                paint.Color = Shade(baseColor, shade).WithAlpha((byte)rng.Next(8, 32));
                canvas.DrawRect((float)rng.NextDouble() * TileSize, (float)rng.NextDouble() * TileSize, 1.5f, 1.5f, paint);
            }
        });
        return new TablePattern(tile, 0.5f, rotation);
    }

    private static TablePattern Speckle(Random rng, float rotation)
    {
        var baseColor = RandomClothColor(rng);
        var tile = RenderTile(canvas =>
        {
            canvas.Clear(baseColor);
            using var paint = new SKPaint { IsAntialias = true };
            int count = rng.Next(120, 320);
            for (int i = 0; i < count; i++)
            {
                float r = 1.5f + (float)rng.NextDouble() * 3.5f;
                // Keep the centre away from the edge so no dot crosses the tile boundary (seamless).
                float x = r + (float)rng.NextDouble() * (TileSize - 2 * r);
                float y = r + (float)rng.NextDouble() * (TileSize - 2 * r);
                float shade = rng.NextDouble() < 0.5 ? 0.6f : 1.5f;
                paint.Color = Shade(baseColor, shade).WithAlpha((byte)rng.Next(25, 70));
                canvas.DrawCircle(x, y, r, paint);
            }
        });
        return new TablePattern(tile, 0.55f, rotation);
    }

    private static TablePattern Checker(Random rng, float rotation)
    {
        var c1 = RandomClothColor(rng);
        var c2 = Shade(c1, rng.NextDouble() < 0.5 ? 0.7f : 1.4f);
        var tile = RenderTile(canvas =>
        {
            canvas.Clear(c1);
            using var paint = new SKPaint { Color = c2 };
            float h = TileSize / 2f;
            canvas.DrawRect(0, 0, h, h, paint);
            canvas.DrawRect(h, h, h, h, paint);
        });
        float cellWorld = 0.22f + (float)rng.NextDouble() * 0.23f; // ≈ 20–40 mm
        return new TablePattern(tile, 2f * cellWorld, rotation);
    }

    private static TablePattern Tartan(Random rng, float rotation)
    {
        var baseColor = RandomClothColor(rng);
        var tile = RenderTile(canvas =>
        {
            canvas.Clear(baseColor);
            using var light = new SKPaint { Color = new SKColor(255, 255, 255, (byte)rng.Next(25, 55)) };
            using var dark = new SKPaint { Color = new SKColor(0, 0, 0, (byte)rng.Next(25, 55)) };
            float w = TileSize * (0.06f + 0.05f * (float)rng.NextDouble());
            // Bands fully inside the tile → seamless when repeated.
            foreach (float p in new[] { TileSize * 0.15f, TileSize * 0.6f })
            {
                canvas.DrawRect(p, 0, w, TileSize, light);
                canvas.DrawRect(0, p, TileSize, w, light);
                canvas.DrawRect(p + w, 0, w * 0.5f, TileSize, dark);
                canvas.DrawRect(0, p + w, TileSize, w * 0.5f, dark);
            }
        });
        return new TablePattern(tile, 0.45f + (float)rng.NextDouble() * 0.2f, rotation);
    }

    private const int WoodTileSize = 512;

    private static TablePattern VarnishedWood(Random rng, float rotation)
    {
        float hue = 20f + (float)rng.NextDouble() * 20f;
        float saturation = 35f + (float)rng.NextDouble() * 35f;
        float value = 55f + (float)rng.NextDouble() * 30f;
        int boards = rng.Next(2, 4);
        float boardWidth = 1.2f + (float)rng.NextDouble() * 0.6f;
        int grainLines = rng.Next(10, 26);
        float grainContrast = 0.08f + (float)rng.NextDouble() * 0.14f;
        float figure = 0.15f + (float)rng.NextDouble() * 0.35f;
        float streaks = 0.06f + (float)rng.NextDouble() * 0.08f;
        uint noiseSeed = (uint)rng.Next();
        var tones = new float[boards];
        var phases = new float[boards];
        for (int b = 0; b < boards; b++)
        {
            tones[b] = 1f + ((float)rng.NextDouble() * 2f - 1f) * 0.07f;
            phases[b] = (float)rng.NextDouble() * 64f;
        }

        var wood = SKColor.FromHsv(hue, saturation, value);
        float boardPixels = (float)WoodTileSize / boards;
        var pixels = new byte[WoodTileSize * WoodTileSize * 4];
        for (int y = 0; y < WoodTileSize; y++)
        {
            int board = Math.Min(boards - 1, (int)(y / boardPixels));
            float across = (y - board * boardPixels) / boardPixels;
            float seam = across * boardPixels < 1.5f ? 0.6f : 1f;
            uint boardSeed = noiseSeed + (uint)board * 0x27D4EB2Fu;
            for (int x = 0; x < WoodTileSize; x++)
            {
                float along = (float)x / WoodTileSize + phases[board];
                float drift = PeriodicNoise(along * 2f, across * 1.3f, 2, boardSeed) - 0.5f
                              + 0.35f * (PeriodicNoise(along * 6f, across * 5f, 6, boardSeed ^ 0x165667B1u) - 0.5f);
                float ring = (across + figure * drift) * grainLines;
                float ringIndex = MathF.Floor(ring);
                float inRing = ring - ringIndex;
                float late = inRing * inRing * inRing * inRing;
                float lineStrength = 0.35f + 0.65f * Lattice((int)ringIndex, board, 1 << 20, boardSeed ^ 0xC2B2AE35u);
                float grain = 1f - grainContrast * lineStrength * late;
                float fibre = 1f + streaks * (PeriodicNoise(along * 8f, across * 170f, 8, boardSeed ^ 0x9E3779B9u) - 0.5f)
                                 + 1.4f * streaks * (PeriodicNoise(along * 3f, across * 36f, 3, boardSeed ^ 0x7FEB352Du) - 0.5f);
                float tone = tones[board] * (1f + 0.12f * (PeriodicNoise(along * 1f, across * 0.8f, 1, boardSeed ^ 0x85EBCA6Bu) - 0.5f));
                float shade = grain * fibre * tone * seam;
                int i = (y * WoodTileSize + x) * 4;
                pixels[i] = Channel(wood.Red, shade, 0.85f);
                pixels[i + 1] = Channel(wood.Green, shade, 1f);
                pixels[i + 2] = Channel(wood.Blue, shade, 1.2f);
                pixels[i + 3] = 255;
            }
        }

        var info = new SKImageInfo(WoodTileSize, WoodTileSize, SKColorType.Rgba8888, SKAlphaType.Premul);
        var tile = SKImage.FromPixelCopy(info, pixels);
        return new TablePattern(tile, boards * boardWidth, rotation);
    }

    private static byte Channel(byte channel, float shade, float darkening)
    {
        float darker = 1f - (1f - shade) * darkening;
        return (byte)Math.Clamp(channel * darker, 0f, 255f);
    }

    private static float PeriodicNoise(float x, float y, int period, uint seed)
    {
        float fx = MathF.Floor(x), fy = MathF.Floor(y);
        int ix = (int)fx, iy = (int)fy;
        float tx = Smooth(x - fx), ty = Smooth(y - fy);
        float a = Lattice(ix, iy, period, seed), b = Lattice(ix + 1, iy, period, seed);
        float c = Lattice(ix, iy + 1, period, seed), d = Lattice(ix + 1, iy + 1, period, seed);
        return (a + (b - a) * tx) + ((c + (d - c) * tx) - (a + (b - a) * tx)) * ty;
    }

    private static float Smooth(float t) => t * t * (3f - 2f * t);

    private static float Lattice(int x, int y, int period, uint seed)
    {
        uint wrapped = (uint)(((x % period) + period) % period);
        uint h = wrapped * 0x8DA6B343u ^ (uint)y * 0xD8163841u ^ seed * 0xCB1AB31Fu;
        h ^= h >> 13;
        h *= 0x5BD1E995u;
        h ^= h >> 15;
        return (h & 0xFFFFFF) / 16777216f;
    }

    // --- Building blocks ---

    private static SKImage RenderTile(Action<SKCanvas> draw)
    {
        var info = new SKImageInfo(TileSize, TileSize, SKColorType.Rgba8888, SKAlphaType.Premul);
        using var surface = SKSurface.Create(info);
        draw(surface.Canvas);
        return surface.Snapshot();
    }

    private static SKColor RandomClothColor(Random rng)
    {
        // Plausible cloth/felt colours: green, blue, red, teal, violet, occasionally grey.
        float[] hues = [130, 145, 160, 210, 225, 0, 350, 275, 180, 200];
        float h = hues[rng.Next(hues.Length)] + (float)(rng.NextDouble() * 16 - 8);
        float s = rng.Next(8) == 0 ? 6 : 30 + (float)rng.NextDouble() * 35; // occasionally almost grey
        float v = 28 + (float)rng.NextDouble() * 30;
        return SKColor.FromHsv((h % 360 + 360) % 360, s, v);
    }

    private static SKColor Shade(SKColor c, float factor) => new(
        (byte)Math.Clamp(c.Red * factor, 0, 255),
        (byte)Math.Clamp(c.Green * factor, 0, 255),
        (byte)Math.Clamp(c.Blue * factor, 0, 255),
        c.Alpha);
}
