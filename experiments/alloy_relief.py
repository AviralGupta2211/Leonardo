"""Extract a signed primary-light difference before denoising.

Use exact same visibility, light and path proposals, MIS weights and samples.
For direct reflection only, shade a second time with the mean roughness.
The second output plane holds the difference between detailed and smooth.
The original path and its continuation probabilities remain unmodified.
"""

import argparse
from pathlib import Path

from .alloy_transfer import build
from .lathe_schema import require


def paired(shader):
    text = shader.decode()

    def replace(old, new):
        nonlocal text
        require(text.count(old) == 1, "Unexpected kernel structure")
        text = text.replace(old, new)

    replace("float prior=0;", "float prior=0; float3 priorDelta=0;")
    replace("albedo+=base.xyz;", "// The albedo plane holds only signed differences.")
    replace(
        "origin+=dir*limit+offset*ng;",
        """
        Finish smoothSurface=mat;
        smoothSurface.a=p[7].x*p[7].x;
        bool measure=depth==0 && p[7].y>0;
        origin+=dir*limit+offset*ng;""",
    )
    replace(
        "L+=T*r.xyz*a.intensity()*(weight(pdf,r.w)/pdf);",
        """
            float3 k=a.intensity()*(weight(pdf,r.w)/pdf);
            L+=T*r.xyz*k;
            if(measure) albedo+=(r.xyz-response(smoothSurface,wi).xyz)*k;""",
    )
    replace(
        "T*=r.xyz/r.w;",
        """
        if(measure) priorDelta=(r.xyz-response(smoothSurface,dir).xyz)/r.w;
        T*=r.xyz/r.w;""",
    )
    replace(
        "L+=T*area.intensity()*weight(prior,area.pdf(dir,t*t));",
        """
                    float3 k=area.intensity()*weight(prior,area.pdf(dir,t*t));
                    L+=T*k;
                    if(depth==1) albedo+=priorDelta*k;""",
    )
    replace("film[p]=packed_float3(color*inv);", "film[p]=packed_float3((color-albedo)*inv);")
    return text.encode()


def restore(smooth, delta):
    import numpy as np

    require(len(smooth) == len(delta) and len(delta) % 12 == 0, "Wrong response size")
    rgb = np.frombuffer(smooth, "<f4") + np.frombuffer(delta, "<f4")
    require(bool(np.isfinite(rgb).all()), "Non-finite relief")
    return rgb.tobytes()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    a = p.parse_args()
    with (a.root / "paired.metal").open("xb") as stream:
        stream.write(paired(build(a.root)))
