# Local environment and surface library

The hybrid mode uses two 1K [Poly Haven CC0 assets](https://polyhaven.com/license). Original files are stored locally and packed into the generated Blender project. No network connection is needed at render time.

| Asset | Source | SHA-256 |
|---|---|---|
| sky.hdr | [Kloofendal 48d Partly Cloudy Pure Sky](https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky) · [HDR](https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/kloofendal_48d_partly_cloudy_puresky_1k.hdr) | `fd94c84997b8a3c353b62c2125a9b44e19509956986a126e472684432a02d798` |
| wood.jpg | [Wood Table 001](https://polyhaven.com/a/wood_table_001) · [diffuse](https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/wood_table_001/wood_table_001_diff_1k.jpg) | `460dd08d240f4a1f02982415048c3c5c200f385db212da18dc7e2df68bf4d0be` |

The sky provides lighting for all hybrid families. The tabletop also uses the wood surface. The procedural path builds the sky and all surfaces from shaders. The scene geometry is generated in both paths.
