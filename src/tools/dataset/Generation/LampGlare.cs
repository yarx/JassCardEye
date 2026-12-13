using System.Numerics;

namespace JassCardEye.Dataset.Generation;

public readonly record struct LampGlare(
    float LampHeight,
    float WidthCardWidths,
    float Strength,
    float HaloScale,
    float HaloStrength,
    float BrightestChannel,
    float SheenWidthCardWidths,
    float SheenElongation,
    float SheenStrength);

public readonly record struct GlareSpot(Vector2 Centre, Vector2 Along, float AlongWidth, float AcrossWidth)
{
    public float NormalisedDistance(Vector2 point)
    {
        var offset = point - Centre;
        float along = Vector2.Dot(offset, Along) / AlongWidth;
        float across = (offset.Y * Along.X - offset.X * Along.Y) / AcrossWidth;
        return MathF.Sqrt(along * along + across * across);
    }
}

public static class LampReflection
{
    public const float MaxCardElongation = 2.5f;
    public const float MaxSheenLengthCardWidths = 8f;
    public const float HaloReachInWidths = 3f;
    public const float SheenReachInWidths = 4f;

    private const float HalfAtHalfWidth = 1.6568542f;

    public static Vector2 MirrorPoint(Vector3 camera, Vector2 lampGround, float lampHeight, float planeHeight)
    {
        float cameraAbove = camera.Z - planeHeight;
        float lampAbove = lampHeight - planeHeight;
        float towardsLamp = cameraAbove / (cameraAbove + lampAbove);
        var cameraGround = new Vector2(camera.X, camera.Y);
        return cameraGround + towardsLamp * (lampGround - cameraGround);
    }

    public static GlareSpot OnCards(CameraPose camera, Vector2 lampGround, LampGlare glare, float planeHeight)
    {
        float width = glare.WidthCardWidths * CardGeometry.WorldWidth;
        return Spot(camera, lampGround, glare.LampHeight, planeHeight, width, 1f, width * MaxCardElongation);
    }

    public static GlareSpot OnTable(CameraPose camera, Vector2 lampGround, LampGlare glare)
    {
        float width = glare.SheenWidthCardWidths * CardGeometry.WorldWidth;
        return Spot(camera, lampGround, glare.LampHeight, 0f, width, glare.SheenElongation,
            MaxSheenLengthCardWidths * CardGeometry.WorldWidth);
    }

    public static float Profile(float normalisedDistance)
    {
        float spread = 1f + HalfAtHalfWidth * normalisedDistance * normalisedDistance;
        return 1f / (spread * spread);
    }

    public static float CardAlpha(LampGlare glare, float normalisedDistance) =>
        1f - (1f - glare.Strength * Profile(normalisedDistance))
           * (1f - glare.HaloStrength * Profile(normalisedDistance / glare.HaloScale));

    public static float SheenAlpha(LampGlare glare, float normalisedDistance) =>
        glare.SheenStrength * Profile(normalisedDistance);

    public static float CardReach(LampGlare glare) => HaloReachInWidths * glare.HaloScale;

    private static GlareSpot Spot(CameraPose camera, Vector2 lampGround, float lampHeight, float planeHeight,
        float width, float elongation, float maxLength)
    {
        var centre = MirrorPoint(camera.Position, lampGround, lampHeight, planeHeight);
        var cameraGround = new Vector2(camera.Position.X, camera.Position.Y);
        var towardsLamp = lampGround - cameraGround;
        var along = towardsLamp.LengthSquared() > 1e-8f ? Vector2.Normalize(towardsLamp) : Vector2.UnitX;
        var toCamera = camera.Position - new Vector3(centre, planeHeight);
        float cosIncidence = Math.Clamp((camera.Position.Z - planeHeight) / toCamera.Length(), 1e-3f, 1f);
        float length = Math.Clamp(width * elongation / cosIncidence, width, MathF.Max(width, maxLength));
        return new GlareSpot(centre, along, length, width);
    }
}
