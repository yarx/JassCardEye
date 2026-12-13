using JassCardEye.Dataset.Cards;

namespace JassCardEye.Dataset.Generation;

public readonly record struct ScanPaperWhite(float BlueToRed, float GreenToRed)
{
    public static readonly ScanPaperWhite French = new(1.09f, 1.08f);
    public static readonly ScanPaperWhite German = new(1.13f, 1.10f);

    public static ScanPaperWhite Of(Deck deck) => deck == Deck.German ? German : French;

    public ChannelGains ToCameraNeutral() => ChannelGains.LumaPreserving(
        1f, LightColour.CameraNeutralGreenToRed / GreenToRed, LightColour.CameraNeutralBlueToRed / BlueToRed);
}

public readonly record struct ChannelGains(float Red, float Green, float Blue)
{
    public static readonly ChannelGains Neutral = new(1f, 1f, 1f);

    private const float LumaRed = 0.299f;
    private const float LumaGreen = 0.587f;
    private const float LumaBlue = 0.114f;

    public float Luma => LumaRed * Red + LumaGreen * Green + LumaBlue * Blue;

    public static ChannelGains LumaPreserving(float red, float green, float blue)
    {
        float luma = new ChannelGains(red, green, blue).Luma;
        return new ChannelGains(red / luma, green / luma, blue / luma);
    }
}

public readonly record struct LightColour(float PaperBlueToRed)
{
    public const float CameraNeutralBlueToRed = 0.965f;
    public const float CameraNeutralGreenToRed = 1f;
    public const float PaperGreenPerBlue = 0.5f;
    public const float GlareWarmerThanPaper = 0.4f;

    public float PaperGreenToRed => GreenToRedAlongLight(PaperBlueToRed);

    public float GlareBlueToRed =>
        PaperBlueToRed - GlareWarmerThanPaper * MathF.Max(0f, CameraNeutralBlueToRed - PaperBlueToRed);

    public ChannelGains Gains => ChannelGains.LumaPreserving(
        1f, PaperGreenToRed / CameraNeutralGreenToRed, PaperBlueToRed / CameraNeutralBlueToRed);

    public (byte Red, byte Green, byte Blue) GlareColour(float brightestChannel)
    {
        float blue = GlareBlueToRed;
        float green = GreenToRedAlongLight(blue);
        float brightest = MathF.Max(1f, MathF.Max(green, blue));
        float scale = brightestChannel / brightest;
        return (ToByte(scale), ToByte(green * scale), ToByte(blue * scale));
    }

    private static float GreenToRedAlongLight(float blueToRed) =>
        CameraNeutralGreenToRed + PaperGreenPerBlue * (blueToRed - CameraNeutralBlueToRed);

    private static byte ToByte(float value) => (byte)Math.Clamp(MathF.Round(value), 0f, 255f);
}
