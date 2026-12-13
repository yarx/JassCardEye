using System.Numerics;
using JassCardEye.Dataset.Cards;

namespace JassCardEye.Dataset.Generation;

public enum GlareVerdict
{
    Readable,
    Unreadable,
    Borderline,
}

public readonly record struct GlareJudgement(
    GlareVerdict Verdict, float LeastWashedCorner, float WashedFaceShare, float? WashedPips, float PeakOnCard)
{
    public bool Touches => PeakOnCard >= GlareLabelRule.VisibleOnCardAlpha;
}

public sealed record PrintMap(float[] Ink)
{
    public const int Across = 20;
    public const int Along = 30;

    public float At(int across, int along) => Ink[along * Across + across];

    public static PrintMap Of(Func<float, float, float> inkAtCellCentre)
    {
        var ink = new float[Across * Along];
        for (int j = 0; j < Along; j++)
            for (int i = 0; i < Across; i++)
                ink[j * Across + i] = inkAtCellCentre((i + 0.5f) / Across, (j + 0.5f) / Along);
        return new PrintMap(ink);
    }
}

public static class GlareLabelRule
{
    public const float WashedAlpha = 0.85f;
    public const float VisibleOnCardAlpha = 0.3f;

    public const int CornerCellsAcross = 5;
    public const int CornerCellsAlong = 5;
    public const float FaceMargin = 0.1f;

    public const float UnreadableFaceShare = 0.5f;
    public const float PipsOfANine = 9f;
    public const float UnreadableWashedPips = 0.5f;

    public const float CornerBand = 0.05f;
    public const float FaceBand = 0.1f;
    public const float WashedPipsBand = 0.25f;

    public static bool ValueRestsOnPipCount(Card card) => card.Rank == Rank.Nine;

    public static GlareJudgement? Judge(Scene scene, Func<Card, PrintMap> printOf)
    {
        if (scene.Glare is not { } glare || scene.Cards.Count == 0)
            return null;
        var top = scene.TopCard;
        var spot = LampReflection.OnCards(scene.Camera, scene.Light.GroundCenter, glare, top.Height);
        var print = ValueRestsOnPipCount(top.Card) ? printOf(top.Card) : null;
        return Judge(top, point => LampReflection.CardAlpha(glare, spot.NormalisedDistance(point)), print);
    }

    public static GlareJudgement Judge(CardPlacement placement, Func<Vector2, float> alpha, PrintMap? print)
    {
        var corners = CardGeometry.WorldCorners(placement);
        var topLeft = new Vector2(corners[0].X, corners[0].Y);
        var across = new Vector2(corners[1].X, corners[1].Y) - topLeft;
        var along = new Vector2(corners[3].X, corners[3].Y) - topLeft;

        var strength = new float[PrintMap.Across, PrintMap.Along];
        float peak = 0f;
        for (int i = 0; i < PrintMap.Across; i++)
            for (int j = 0; j < PrintMap.Along; j++)
            {
                float u = (i + 0.5f) / PrintMap.Across, v = (j + 0.5f) / PrintMap.Along;
                strength[i, j] = alpha(topLeft + u * across + v * along);
                peak = MathF.Max(peak, strength[i, j]);
            }

        float leastWashedCorner = float.MaxValue;
        foreach (var (firstAcross, firstAlong) in new[]
                 {
                     (0, 0), (PrintMap.Across - CornerCellsAcross, 0),
                     (PrintMap.Across - CornerCellsAcross, PrintMap.Along - CornerCellsAlong),
                     (0, PrintMap.Along - CornerCellsAlong),
                 })
        {
            float sum = 0f;
            for (int i = firstAcross; i < firstAcross + CornerCellsAcross; i++)
                for (int j = firstAlong; j < firstAlong + CornerCellsAlong; j++)
                    sum += strength[i, j];
            leastWashedCorner = MathF.Min(leastWashedCorner, sum / (CornerCellsAcross * CornerCellsAlong));
        }

        int faceCells = 0, washedFaceCells = 0;
        float ink = 0f, washedInk = 0f;
        for (int i = 0; i < PrintMap.Across; i++)
            for (int j = 0; j < PrintMap.Along; j++)
            {
                bool washed = strength[i, j] >= WashedAlpha;
                float u = (i + 0.5f) / PrintMap.Across, v = (j + 0.5f) / PrintMap.Along;
                if (u >= FaceMargin && u <= 1f - FaceMargin && v >= FaceMargin && v <= 1f - FaceMargin)
                {
                    faceCells++;
                    if (washed) washedFaceCells++;
                }
                if (print is not null)
                {
                    ink += print.At(i, j);
                    if (washed) washedInk += print.At(i, j);
                }
            }
        float washedFaceShare = (float)washedFaceCells / faceCells;
        float? washedPips = print is null ? null : ink > 0f ? washedInk / ink * PipsOfANine : 0f;

        bool clearlyUnreadable = leastWashedCorner >= WashedAlpha + CornerBand
                                 || washedFaceShare >= UnreadableFaceShare + FaceBand
                                 || washedPips >= UnreadableWashedPips + WashedPipsBand;
        bool nearALimit = MathF.Abs(leastWashedCorner - WashedAlpha) < CornerBand
                          || MathF.Abs(washedFaceShare - UnreadableFaceShare) < FaceBand
                          || (washedPips is { } pips && MathF.Abs(pips - UnreadableWashedPips) < WashedPipsBand);

        var verdict = clearlyUnreadable ? GlareVerdict.Unreadable
            : nearALimit ? GlareVerdict.Borderline
            : GlareVerdict.Readable;
        return new GlareJudgement(verdict, leastWashedCorner, washedFaceShare, washedPips, peak);
    }
}
