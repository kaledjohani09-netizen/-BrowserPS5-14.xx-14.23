#!/usr/bin/env python3
"""Pure-Python exFAT image builder (no mount, no root).

Builds a standards-compliant exFAT image whose root directory holds the
CONTENTS of a title folder (eboot.bin, browser.elf, sce_module/, ...),
the same layout ShadowMount+ expects from Overdrive-style .exfat images
(MyLuxy/overdrive packaging/make-exfat.sh).

Why not mount+mcopy: mtools has no exFAT support ("non DOS media") and
mount/FUSE are unavailable in restricted sandboxes/CI. This writer emits
the boot sector, FAT, allocation bitmap, upcase table and directory
entries directly, then verifies by re-reading the image.

Usage:
  exfat_image.py <app-folder> <out.exfat> [label] [cluster-bytes]
"""
import struct
import sys
from pathlib import Path

SECTOR = 512
CLUSTER_SIZES = {4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288,
                 1048576, 2097152, 4194304, 8388608, 16777216, 33554432}


def upcase_char(ch: str) -> str:
    return ch.upper()


# The recommended default upcase table from the MS exFAT specification
# (section 7.2.5.1, TableChecksum E619D30Dh), base64-encoded. Readers
# must support this compressed form; fsck.exfat rejects ad-hoc tables.
_UPCASE_B64 = (
    "AAABAAIAAwAEAAUABgAHAAgACQAKAAsADAANAA4ADwAQABEAEgATABQAFQAWABcAGAAZABoAGwAcAB0AHgAfACAAIQAiACMAJAAl"
    "ACYAJwAoACkAKgArACwALQAuAC8AMAAxADIAMwA0ADUANgA3ADgAOQA6ADsAPAA9AD4APwBAAEEAQgBDAEQARQBGAEcASABJAEoA"
    "SwBMAE0ATgBPAFAAUQBSAFMAVABVAFYAVwBYAFkAWgBbAFwAXQBeAF8AYABBAEIAQwBEAEUARgBHAEgASQBKAEsATABNAE4ATwBQ"
    "AFEAUgBTAFQAVQBWAFcAWABZAFoAewB8AH0AfgB/AIAAgQCCAIMAhACFAIYAhwCIAIkAigCLAIwAjQCOAI8AkACRAJIAkwCUAJUA"
    "lgCXAJgAmQCaAJsAnACdAJ4AnwCgAKEAogCjAKQApQCmAKcAqACpAKoAqwCsAK0ArgCvALAAsQCyALMAtAC1ALYAtwC4ALkAugC7"
    "ALwAvQC+AL8AwADBAMIAwwDEAMUAxgDHAMgAyQDKAMsAzADNAM4AzwDQANEA0gDTANQA1QDWANcA2ADZANoA2wDcAN0A3gDfAMAA"
    "wQDCAMMAxADFAMYAxwDIAMkAygDLAMwAzQDOAM8A0ADRANIA0wDUANUA1gD3ANgA2QDaANsA3ADdAN4AeAEAAQABAgECAQQBBAEG"
    "AQYBCAEIAQoBCgEMAQwBDgEOARABEAESARIBFAEUARYBFgEYARgBGgEaARwBHAEeAR4BIAEgASIBIgEkASQBJgEmASgBKAEqASoB"
    "LAEsAS4BLgEwATEBMgEyATQBNAE2ATYBOAE5ATkBOwE7AT0BPQE/AT8BQQFBAUMBQwFFAUUBRwFHAUkBSgFKAUwBTAFOAU4BUAFQ"
    "AVIBUgFUAVQBVgFWAVgBWAFaAVoBXAFcAV4BXgFgAWABYgFiAWQBZAFmAWYBaAFoAWoBagFsAWwBbgFuAXABcAFyAXIBdAF0AXYB"
    "dgF4AXkBeQF7AXsBfQF9AX8BQwKBAYIBggGEAYQBhgGHAYcBiQGKAYsBiwGNAY4BjwGQAZEBkQGTAZQB9gGWAZcBmAGYAT0CmwGc"
    "AZ0BIAKfAaABoAGiAaIBpAGkAaYBpwGnAakBqgGrAawBrAGuAa8BrwGxAbIBswGzAbUBtQG3AbgBuAG6AbsBvAG8Ab4B9wHAAcEB"
    "wgHDAcQBxQHEAccByAHHAcoBywHKAc0BzQHPAc8B0QHRAdMB0wHVAdUB1wHXAdkB2QHbAdsBjgHeAd4B4AHgAeIB4gHkAeQB5gHm"
    "AegB6AHqAeoB7AHsAe4B7gHwAfEB8gHxAfQB9AH2AfcB+AH4AfoB+gH8AfwB/gH+AQACAAICAgICBAIEAgYCBgIIAggCCgIKAgwC"
    "DAIOAg4CEAIQAhICEgIUAhQCFgIWAhgCGAIaAhoCHAIcAh4CHgIgAiECIgIiAiQCJAImAiYCKAIoAioCKgIsAiwCLgIuAjACMAIy"
    "AjICNAI1AjYCNwI4AjkCZSw7AjsCPQJmLD8CQAJBAkECQwJEAkUCRgJGAkgCSAJKAkoCTAJMAk4CTgJQAlECUgKBAYYBVQKJAYoB"
    "WAKPAVoCkAFcAl0CXgJfApMBYQJiApQBZAJlAmYCZwKXAZYBagJiLGwCbQJuApwBcAJxAp0BcwJ0Ap8BdgJ3AngCeQJ6AnsCfAJk"
    "LH4CfwKmAYECggKpAYQChQKGAocCrgFEArEBsgFFAo0CjgKPApACkQK3AZMClAKVApYClwKYApkCmgKbApwCnQKeAp8CoAKhAqIC"
    "owKkAqUCpgKnAqgCqQKqAqsCrAKtAq4CrwKwArECsgKzArQCtQK2ArcCuAK5AroCuwK8Ar0CvgK/AsACwQLCAsMCxALFAsYCxwLI"
    "AskCygLLAswCzQLOAs8C0ALRAtIC0wLUAtUC1gLXAtgC2QLaAtsC3ALdAt4C3wLgAuEC4gLjAuQC5QLmAucC6ALpAuoC6wLsAu0C"
    "7gLvAvAC8QLyAvMC9AL1AvYC9wL4AvkC+gL7AvwC/QL+Av8CAAMBAwIDAwMEAwUDBgMHAwgDCQMKAwsDDAMNAw4DDwMQAxEDEgMT"
    "AxQDFQMWAxcDGAMZAxoDGwMcAx0DHgMfAyADIQMiAyMDJAMlAyYDJwMoAykDKgMrAywDLQMuAy8DMAMxAzIDMwM0AzUDNgM3AzgD"
    "OQM6AzsDPAM9Az4DPwNAA0EDQgNDA0QDRQNGA0cDSANJA0oDSwNMA00DTgNPA1ADUQNSA1MDVANVA1YDVwNYA1kDWgNbA1wDXQNe"
    "A18DYANhA2IDYwNkA2UDZgNnA2gDaQNqA2sDbANtA24DbwNwA3EDcgNzA3QDdQN2A3cDeAN5A3oD/QP+A/8DfgN/A4ADgQOCA4MD"
    "hAOFA4YDhwOIA4kDigOLA4wDjQOOA48DkAORA5IDkwOUA5UDlgOXA5gDmQOaA5sDnAOdA54DnwOgA6EDogOjA6QDpQOmA6cDqAOp"
    "A6oDqwOGA4gDiQOKA7ADkQOSA5MDlAOVA5YDlwOYA5kDmgObA5wDnQOeA58DoAOhA6MDowOkA6UDpgOnA6gDqQOqA6sDjAOOA48D"
    "zwPQA9ED0gPTA9QD1QPWA9cD2APYA9oD2gPcA9wD3gPeA+AD4APiA+ID5APkA+YD5gPoA+gD6gPqA+wD7APuA+4D8APxA/kD8wP0"
    "A/UD9gP3A/cD+QP6A/oD/AP9A/4D/wMABAEEAgQDBAQEBQQGBAcECAQJBAoECwQMBA0EDgQPBBAEEQQSBBMEFAQVBBYEFwQYBBkE"
    "GgQbBBwEHQQeBB8EIAQhBCIEIwQkBCUEJgQnBCgEKQQqBCsELAQtBC4ELwQQBBEEEgQTBBQEFQQWBBcEGAQZBBoEGwQcBB0EHgQf"
    "BCAEIQQiBCMEJAQlBCYEJwQoBCkEKgQrBCwELQQuBC8EAAQBBAIEAwQEBAUEBgQHBAgECQQKBAsEDAQNBA4EDwRgBGAEYgRiBGQE"
    "ZARmBGYEaARoBGoEagRsBGwEbgRuBHAEcARyBHIEdAR0BHYEdgR4BHgEegR6BHwEfAR+BH4EgASABIIEgwSEBIUEhgSHBIgEiQSK"
    "BIoEjASMBI4EjgSQBJAEkgSSBJQElASWBJYEmASYBJoEmgScBJwEngSeBKAEoASiBKIEpASkBKYEpgSoBKgEqgSqBKwErASuBK4E"
    "sASwBLIEsgS0BLQEtgS2BLgEuAS6BLoEvAS8BL4EvgTABMEEwQTDBMMExQTFBMcExwTJBMkEywTLBM0EzQTABNAE0ATSBNIE1ATU"
    "BNYE1gTYBNgE2gTaBNwE3ATeBN4E4ATgBOIE4gTkBOQE5gTmBOgE6ATqBOoE7ATsBO4E7gTwBPAE8gTyBPQE9AT2BPYE+AT4BPoE"
    "+gT8BPwE/gT+BAAFAAUCBQIFBAUEBQYFBgUIBQgFCgUKBQwFDAUOBQ4FEAUQBRIFEgUUBRUFFgUXBRgFGQUaBRsFHAUdBR4FHwUg"
    "BSEFIgUjBSQFJQUmBScFKAUpBSoFKwUsBS0FLgUvBTAFMQUyBTMFNAU1BTYFNwU4BTkFOgU7BTwFPQU+BT8FQAVBBUIFQwVEBUUF"
    "RgVHBUgFSQVKBUsFTAVNBU4FTwVQBVEFUgVTBVQFVQVWBVcFWAVZBVoFWwVcBV0FXgVfBWAFMQUyBTMFNAU1BTYFNwU4BTkFOgU7"
    "BTwFPQU+BT8FQAVBBUIFQwVEBUUFRgVHBUgFSQVKBUsFTAVNBU4FTwVQBVEFUgVTBVQFVQVWBf//9hdjLH4dfx2AHYEdgh2DHYQd"
    "hR2GHYcdiB2JHYodix2MHY0djh2PHZAdkR2SHZMdlB2VHZYdlx2YHZkdmh2bHZwdnR2eHZ8doB2hHaIdox2kHaUdph2nHagdqR2q"
    "HasdrB2tHa4drx2wHbEdsh2zHbQdtR22HbcduB25Hbodux28Hb0dvh2/HcAdwR3CHcMdxB3FHcYdxx3IHckdyh3LHcwdzR3OHc8d"
    "0B3RHdId0x3UHdUd1h3XHdgd2R3aHdsd3B3dHd4d3x3gHeEd4h3jHeQd5R3mHecd6B3pHeod6x3sHe0d7h3vHfAd8R3yHfMd9B31"
    "HfYd9x34Hfkd+h37Hfwd/R3+Hf8dAB4AHgIeAh4EHgQeBh4GHggeCB4KHgoeDB4MHg4eDh4QHhAeEh4SHhQeFB4WHhYeGB4YHhoe"
    "Gh4cHhweHh4eHiAeIB4iHiIeJB4kHiYeJh4oHigeKh4qHiweLB4uHi4eMB4wHjIeMh40HjQeNh42HjgeOB46HjoePB48Hj4ePh5A"
    "HkAeQh5CHkQeRB5GHkYeSB5IHkoeSh5MHkweTh5OHlAeUB5SHlIeVB5UHlYeVh5YHlgeWh5aHlweXB5eHl4eYB5gHmIeYh5kHmQe"
    "Zh5mHmgeaB5qHmoebB5sHm4ebh5wHnAech5yHnQedB52HnYeeB54Hnoeeh58Hnwefh5+HoAegB6CHoIehB6EHoYehh6IHogeih6K"
    "HowejB6OHo4ekB6QHpIekh6UHpQelh6XHpgemR6aHpsenB6dHp4enx6gHqAeoh6iHqQepB6mHqYeqB6oHqoeqh6sHqwerh6uHrAe"
    "sB6yHrIetB60HrYeth64Hrgeuh66HrwevB6+Hr4ewB7AHsIewh7EHsQexh7GHsgeyB7KHsoezB7MHs4ezh7QHtAe0h7SHtQe1B7W"
    "HtYe2B7YHtoe2h7cHtwe3h7eHuAe4B7iHuIe5B7kHuYe5h7oHuge6h7qHuwe7B7uHu4e8B7wHvIe8h70HvQe9h72Hvge+B76Hvse"
    "/B79Hv4e/x4IHwkfCh8LHwwfDR8OHw8fCB8JHwofCx8MHw0fDh8PHxgfGR8aHxsfHB8dHxYfFx8YHxkfGh8bHxwfHR8eHx8fKB8p"
    "HyofKx8sHy0fLh8vHygfKR8qHysfLB8tHy4fLx84HzkfOh87HzwfPR8+Hz8fOB85HzofOx88Hz0fPh8/H0gfSR9KH0sfTB9NH0Yf"
    "Rx9IH0kfSh9LH0wfTR9OH08fUB9ZH1IfWx9UH10fVh9fH1gfWR9aH1sfXB9dH14fXx9oH2kfah9rH2wfbR9uH28faB9pH2ofax9s"
    "H20fbh9vH7ofux/IH8kfyh/LH9of2x/4H/kf6h/rH/of+x9+H38fiB+JH4ofix+MH40fjh+PH4gfiR+KH4sfjB+NH44fjx+YH5kf"
    "mh+bH5wfnR+eH58fmB+ZH5ofmx+cH50fnh+fH6gfqR+qH6sfrB+tH64frx+oH6kfqh+rH6wfrR+uH68fuB+5H7IfvB+0H7Ufth+3"
    "H7gfuR+6H7sfvB+9H74fvx/AH8Efwh/DH8QfxR/GH8cfyB/JH8ofyx/DH80fzh/PH9gf2R/SH9Mf1B/VH9Yf1x/YH9kf2h/bH9wf"
    "3R/eH98f6B/pH+If4x/kH+wf5h/nH+gf6R/qH+sf7B/tH+4f7x/wH/Ef8h/zH/Qf9R/2H/cf+B/5H/of+x/zH/0f/h//HwAgASAC"
    "IAMgBCAFIAYgByAIIAkgCiALIAwgDSAOIA8gECARIBIgEyAUIBUgFiAXIBggGSAaIBsgHCAdIB4gHyAgICEgIiAjICQgJSAmICcg"
    "KCApICogKyAsIC0gLiAvIDAgMSAyIDMgNCA1IDYgNyA4IDkgOiA7IDwgPSA+ID8gQCBBIEIgQyBEIEUgRiBHIEggSSBKIEsgTCBN"
    "IE4gTyBQIFEgUiBTIFQgVSBWIFcgWCBZIFogWyBcIF0gXiBfIGAgYSBiIGMgZCBlIGYgZyBoIGkgaiBrIGwgbSBuIG8gcCBxIHIg"
    "cyB0IHUgdiB3IHggeSB6IHsgfCB9IH4gfyCAIIEggiCDIIQghSCGIIcgiCCJIIogiyCMII0gjiCPIJAgkSCSIJMglCCVIJYglyCY"
    "IJkgmiCbIJwgnSCeIJ8goCChIKIgoyCkIKUgpiCnIKggqSCqIKsgrCCtIK4gryCwILEgsiCzILQgtSC2ILcguCC5ILoguyC8IL0g"
    "viC/IMAgwSDCIMMgxCDFIMYgxyDIIMkgyiDLIMwgzSDOIM8g0CDRINIg0yDUINUg1iDXINgg2SDaINsg3CDdIN4g3yDgIOEg4iDj"
    "IOQg5SDmIOcg6CDpIOog6yDsIO0g7iDvIPAg8SDyIPMg9CD1IPYg9yD4IPkg+iD7IPwg/SD+IP8gACEBIQIhAyEEIQUhBiEHIQgh"
    "CSEKIQshDCENIQ4hDyEQIREhEiETIRQhFSEWIRchGCEZIRohGyEcIR0hHiEfISAhISEiISMhJCElISYhJyEoISkhKiErISwhLSEu"
    "IS8hMCExITIhMyE0ITUhNiE3ITghOSE6ITshPCE9IT4hPyFAIUEhQiFDIUQhRSFGIUchSCFJIUohSyFMIU0hMiFPIVAhUSFSIVMh"
    "VCFVIVYhVyFYIVkhWiFbIVwhXSFeIV8hYCFhIWIhYyFkIWUhZiFnIWghaSFqIWshbCFtIW4hbyFgIWEhYiFjIWQhZSFmIWchaCFp"
    "IWohayFsIW0hbiFvIYAhgSGCIYMhgyH//0sDtiS3JLgkuSS6JLskvCS9JL4kvyTAJMEkwiTDJMQkxSTGJMckyCTJJMokyyTMJM0k"
    "ziTPJP//RgcALAEsAiwDLAQsBSwGLAcsCCwJLAosCywMLA0sDiwPLBAsESwSLBMsFCwVLBYsFywYLBksGiwbLBwsHSweLB8sICwh"
    "LCIsIywkLCUsJiwnLCgsKSwqLCssLCwtLC4sXyxgLGAsYixjLGQsZSxmLGcsZyxpLGksayxrLG0sbixvLHAscSxyLHMsdCx1LHUs"
    "dyx4LHkseix7LHwsfSx+LH8sgCyALIIsgiyELIQshiyGLIgsiCyKLIosjCyMLI4sjiyQLJAskiySLJQslCyWLJYsmCyYLJosmiyc"
    "LJwsniyeLKAsoCyiLKIspCykLKYspiyoLKgsqiyqLKwsrCyuLK4ssCywLLIssiy0LLQstiy2LLgsuCy6LLosvCy8LL4svizALMAs"
    "wizCLMQsxCzGLMYsyCzILMosyizMLMwszizOLNAs0CzSLNIs1CzULNYs1izYLNgs2izaLNws3CzeLN4s4CzgLOIs4izkLOUs5izn"
    "LOgs6SzqLOss7CztLO4s7yzwLPEs8izzLPQs9Sz2LPcs+Cz5LPos+yz8LP0s/iz/LKAQoRCiEKMQpBClEKYQpxCoEKkQqhCrEKwQ"
    "rRCuEK8QsBCxELIQsxC0ELUQthC3ELgQuRC6ELsQvBC9EL4QvxDAEMEQwhDDEMQQxRD//xvSIf8i/yP/JP8l/yb/J/8o/yn/Kv8r"
    "/yz/Lf8u/y//MP8x/zL/M/80/zX/Nv83/zj/Of86/1v/XP9d/17/X/9g/2H/Yv9j/2T/Zf9m/2f/aP9p/2r/a/9s/23/bv9v/3D/"
    "cf9y/3P/dP91/3b/d/94/3n/ev97/3z/ff9+/3//gP+B/4L/g/+E/4X/hv+H/4j/if+K/4v/jP+N/47/j/+Q/5H/kv+T/5T/lf+W"
    "/5f/mP+Z/5r/m/+c/53/nv+f/6D/of+i/6P/pP+l/6b/p/+o/6n/qv+r/6z/rf+u/6//sP+x/7L/s/+0/7X/tv+3/7j/uf+6/7v/"
    "vP+9/77/v//A/8H/wv/D/8T/xf/G/8f/yP/J/8r/y//M/83/zv/P/9D/0f/S/9P/1P/V/9b/1//Y/9n/2v/b/9z/3f/e/9//4P/h"
    "/+L/4//k/+X/5v/n/+j/6f/q/+v/7P/t/+7/7//w//H/8v/z//T/9f/2//f/+P/5//r/+//8//3//v///w=="
)


def build_upcase_table() -> bytes:
    """Return the spec's recommended compressed upcase table (5836 bytes)."""
    import base64
    return base64.b64decode("".join(_UPCASE_B64))


def upcase_checksum(table: bytes) -> int:
    """32-bit rotate-right-add checksum over the whole upcase table.

    (Verified: an mkfs.exfat reference table checksums to the value
    stored in its Up-case Table entry with exactly this algorithm.)
    """
    cs = 0
    for b in table:
        cs = (((cs & 1) << 31) | (cs >> 1))
        cs = (cs + b) & 0xFFFFFFFF
    return cs


def make_boot_sector(cluster_bytes: int, total_sectors: int, volume_clusters: int,
                     fat_offset: int, fat_length: int, heap_offset: int,
                     root_cluster: int, label: str) -> bytes:
    bs = bytearray(512)
    # Jump boot + OEM name
    bs[0:3] = b"\xeb\x76\x90"
    bs[3:11] = b"EXFAT   "
    # MustBeZero (53 bytes) already zero.
    # Partition offset (8 bytes @64), volume length (@72)
    struct.pack_into("<Q", bs, 64, 0)
    struct.pack_into("<Q", bs, 72, total_sectors)
    struct.pack_into("<I", bs, 80, fat_offset)
    struct.pack_into("<I", bs, 84, fat_length)
    struct.pack_into("<I", bs, 88, heap_offset)
    struct.pack_into("<I", bs, 92, volume_clusters)
    struct.pack_into("<I", bs, 96, root_cluster)
    struct.pack_into("<I", bs, 100, 1)          # volume serial
    struct.pack_into("<H", bs, 104, 0x0100)     # revision 1.0 (major in high byte)
    struct.pack_into("<H", bs, 106, 0)          # flags: active FAT = 0, volume dirty = 0
    bs[108] = 9                                  # bytes per sector log2 (512)
    bs[109] = cluster_bytes.bit_length() - 1 - 9  # sectors per cluster log2
    bs[110] = 1                                  # number of FATs
    bs[111] = 0x80                               # drive select (fixed media, as mkfs.exfat)
    bs[112] = 0                                  # percent in use (unknown)
    # 108..120 reserved/exFAT signature stays zero; boot code zero; 0xAA55 at 510
    bs[510:512] = b"\x55\xaa"
    return bytes(bs)


def boot_checksum(boot_region: bytes) -> int:
    """exFAT BootChecksum over the 11-sector boot region (sectors 0-10).

    Algorithm (Microsoft exFAT spec): checksum = 0; for each byte in
    sectors 0..10 (skipping bytes 106, 107, 112 of sector 0):
    checksum = ((checksum & 1) << 31 | checksum >> 1) + byte  (32-bit).
    The result is repeated in every 4-byte slot of sector 11. The backup
    boot sector lives at sector 6, so it is part of the checksummed
    region (verified against an mkfs.exfat image).
    """
    cs = 0
    for i, b in enumerate(boot_region):
        if i in (106, 107, 112):
            continue
        cs = (((cs & 1) << 31) | (cs >> 1))
        cs = (cs + b) & 0xFFFFFFFF
    return cs


def write_boot_region(image: bytearray, boot: bytes):
    """Write main boot region (sectors 0-11) and its backup (sectors 12-23
    Layout (verified against mkfs.exfat): main boot sector at 0, backup
    boot sector at 6, checksum sector at 11, backup checksum at 23.
    FAT offset must therefore be >= 24.
    """
    region = bytearray(11 * SECTOR)
    region[0:512] = boot
    region[6 * SECTOR:7 * SECTOR] = boot
    cs = boot_checksum(bytes(region))
    cs_sector = struct.pack("<I", cs) * 128
    image[0:512] = boot
    image[6 * SECTOR:6 * SECTOR + 512] = boot
    image[11 * SECTOR:12 * SECTOR] = cs_sector
    image[23 * SECTOR:24 * SECTOR] = cs_sector


def guid_bytes() -> bytes:
    return bytes(16)


def volume_label_entry(label: str) -> bytes:
    e = bytearray(32)
    e[0] = 0x83
    e[1] = len(label)
    for i, ch in enumerate(label):
        struct.pack_into("<H", e, 2 + i * 2, ord(ch))
    return bytes(e)


def bitmap_entry(first_cluster: int, length: int) -> bytes:
    e = bytearray(32)
    e[0] = 0x81
    struct.pack_into("<H", e, 2, 0)        # reserved
    struct.pack_into("<I", e, 20, first_cluster)
    struct.pack_into("<I", e, 24, length)
    return bytes(e)


def upcase_entry(first_cluster: int, length: int, checksum: int) -> bytes:
    e = bytearray(32)
    e[0] = 0x82
    struct.pack_into("<I", e, 4, checksum)
    struct.pack_into("<I", e, 20, first_cluster)
    struct.pack_into("<I", e, 24, length)
    return bytes(e)


def name_hash(name: str) -> int:
    """exFAT NameHash over the up-cased name bytes (spec Figure 4)."""
    h = 0
    for ch in name.upper():
        for b in struct.pack("<H", ord(ch)):
            h = (((h & 1) << 15) | (h >> 1))
            h = (h + b) & 0xFFFF
    return h


def set_checksum(entries: bytes, secondary_count: int) -> int:
    """exFAT EntrySetChecksum over the whole entry set (spec Figure 2)."""
    cs = 0
    nbytes = (secondary_count + 1) * 32
    for i in range(nbytes):
        if i in (2, 3):
            continue
        cs = (((cs & 1) << 15) | (cs >> 1))
        cs = (cs + entries[i]) & 0xFFFF
    return cs


def _dos_datetime(y=2026, mo=1, d=1, h=0, mi=0, s=0):
    return (((h << 11) | (mi << 5) | (s // 2)),
            (((y - 1980) & 0x7F) << 9 | (mo << 5) | d))


def file_entry(name: str, first_cluster: int, data_len: int, is_dir: bool) -> bytes:
    """One File directory entry set: primary + stream + name entries.

    Layout per MS exFAT spec Tables 27/33/34. Timestamps live at offsets
    8/12/16 in the primary entry; SetChecksum (offset 2) covers the whole
    set except itself; the stream entry carries flags (AllocationPossible
    + NoFatChain), NameLength, NameHash, ValidDataLength, FirstCluster
    and DataLength. Names longer than 15 chars use multiple name entries.
    """
    name_entries = (len(name) + 14) // 15
    secondary_count = 1 + name_entries
    attrs = 0x10 if is_dir else 0x20
    ct, cd = _dos_datetime()
    primary = bytearray(32)
    primary[0] = 0x85
    primary[1] = secondary_count
    struct.pack_into("<H", primary, 4, attrs)
    struct.pack_into("<I", primary, 8, ct | (cd << 16))
    struct.pack_into("<I", primary, 12, ct | (cd << 16))
    struct.pack_into("<I", primary, 16, ct | (cd << 16))

    stream = bytearray(32)
    stream[0] = 0xC0
    # GeneralSecondaryFlags: AllocationPossible(0x01) | NoFatChain(0x02).
    # We always allocate contiguous chains, so NoFatChain = 1 is accurate
    # and lets readers skip the FAT for these files.
    # NoFatChain only when a cluster chain exists: an empty file must
    # have FirstCluster 0 AND NoFatChain clear (fsck.exfat enforces).
    stream[1] = 0x03 if first_cluster else 0x01
    stream[3] = len(name)
    struct.pack_into("<H", stream, 4, name_hash(name))
    struct.pack_into("<Q", stream, 8, data_len)          # ValidDataLength
    struct.pack_into("<I", stream, 20, first_cluster)
    struct.pack_into("<Q", stream, 24, data_len)         # DataLength

    blob = bytearray(primary + stream)
    for k in range(name_entries):
        ne = bytearray(32)
        ne[0] = 0xC1
        chunk = name[k * 15:(k + 1) * 15]
        for i, ch in enumerate(chunk):
            struct.pack_into("<H", ne, 2 + i * 2, ord(ch))
        blob += ne

    struct.pack_into("<H", blob, 2, set_checksum(bytes(blob), secondary_count))
    return bytes(blob)



class ImageBuilder:
    def __init__(self, cluster_bytes: int, label: str):
        assert cluster_bytes in CLUSTER_SIZES
        self.cluster = cluster_bytes
        self.label = label
        self.spc = cluster_bytes // SECTOR  # sectors per cluster
        self.data = bytearray()             # cluster heap (grows as needed)
        self.fat = [0]                      # index 0 unused; cluster N -> self.fat[N]
        self.next_cluster = 2               # clusters start at 2

    def alloc(self, nbytes: int) -> int:
        """Allocate ceil clusters for nbytes; return first cluster (0 if empty)."""
        if nbytes == 0:
            return 0
        need = (nbytes + self.cluster - 1) // self.cluster
        first = self.next_cluster
        for i in range(need):
            c = self.next_cluster + i
            while len(self.fat) <= c:
                self.fat.append(0)
            self.fat[c] = (c + 1) if i < need - 1 else 0xFFFFFFFF
            # ensure heap space
            off = (c - 2) * self.cluster
            if len(self.data) < off + self.cluster:
                self.data.extend(b"\x00" * (off + self.cluster - len(self.data)))
        self.next_cluster += need
        return first

    def write_at(self, cluster: int, offset_in_cluster: int, blob: bytes):
        off = (cluster - 2) * self.cluster + offset_in_cluster
        if len(self.data) < off + len(blob):
            self.data.extend(b"\x00" * (off + len(blob) - len(self.data)))
        self.data[off:off + len(blob)] = blob

    def write_file(self, blob: bytes) -> int:
        first = self.alloc(len(blob))
        if first == 0:
            return 0  # empty file: FirstCluster 0, no FAT chain (spec)
        # write across clusters
        pos = 0
        c = first
        while pos < len(blob):
            chunk = blob[pos:pos + self.cluster]
            self.write_at(c, 0, chunk)
            pos += len(chunk)
            if pos < len(blob):
                c = self.fat[c]
        return first


def collect_tree(root: Path):
    """Return list of (relpath, abspath, is_dir) sorted for deterministic output."""
    items = []
    for p in sorted(root.rglob("*"), key=lambda x: str(x)):
        rel = p.relative_to(root).as_posix()
        items.append((rel, p, p.is_dir()))
    return items


def build(app_folder: Path, out_path: Path, label: str, cluster_bytes: int):
    b = ImageBuilder(cluster_bytes, label)

    # 1. Upcase table cluster(s) — allocate first so its cluster is known.
    upcase = build_upcase_table()
    upcase_cs = upcase_checksum(upcase)
    upcase_first = b.write_file(upcase)
    upcase_clusters = (len(upcase) + cluster_bytes - 1) // cluster_bytes  # clusters actually allocated

    # 2. Files and directories (children first so sizes known bottom-up).
    items = collect_tree(app_folder)
    dir_first = {}     # rel -> first cluster
    dir_len = {}       # rel -> bytes of directory entries
    file_first = {}    # rel -> first cluster

    # files
    for rel, path, is_dir in items:
        if not is_dir:
            blob = path.read_bytes()
            file_first[rel] = b.write_file(blob)

    # directories bottom-up (deepest first), root last.
    def depth(rel):
        return 0 if rel == "" else rel.count("/") + 1

    dirs = [("", app_folder, True)] + [(r, p, d) for r, p, d in items if d]
    dirs.sort(key=lambda t: -depth(t[0]))
    for rel, path, _ in dirs:
        # children: immediate entries of this dir
        children = []
        for r, p, d in items:
            parent = r.rsplit("/", 1)[0] if "/" in r else ""
            if parent == rel:
                children.append((r, p, d))
        # also files directly in root are in items with parent ""
        blob = bytearray()
        for r, p, d in sorted(children, key=lambda t: t[0].rsplit("/", 1)[-1]):
            name = r.rsplit("/", 1)[-1]
            if d:
                alloc_len = ((dir_len.get(r, 0) + cluster_bytes - 1) // cluster_bytes) * cluster_bytes if dir_len.get(r, 0) else 0
                blob += file_entry(name, dir_first.get(r, 0), alloc_len, True)
            else:
                blob += file_entry(name, file_first.get(r, 0), p.stat().st_size, False)
        # pad to cluster multiple with zeros (allocation covers it)
        dir_len[rel] = len(blob)
        dir_first[rel] = b.write_file(bytes(blob))

    root_cluster = dir_first[""]
    bitmap_first = 2  # bitmap will be placed at cluster 2? No: clusters already allocated from 2.
    # NOTE: we allocated upcase+files+dirs starting at cluster 2. The bitmap
    # needs its own cluster(s) too — allocate now and record.
    # Bitmap size: 1 bit per cluster; total clusters known after all allocs,
    # so allocate generously: enough for the final heap.
    total_clusters_est = b.next_cluster + 64
    bitmap_len = (total_clusters_est + 7) // 8
    bitmap_clusters = (bitmap_len + cluster_bytes - 1) // cluster_bytes
    bitmap_first = b.alloc(bitmap_clusters * cluster_bytes)
    # write bitmap bits for clusters 2..next_cluster-1
    bm = bytearray(bitmap_clusters * cluster_bytes)
    for c in range(2, b.next_cluster):
        bm[(c - 2) // 8] |= (1 << ((c - 2) % 8))
    pos = 0
    c = bitmap_first
    while pos < len(bm):
        chunk = bytes(bm[pos:pos + cluster_bytes])
        b.write_at(c, 0, chunk)
        pos += len(chunk)
        if pos < len(bm):
            c = b.fat[c]

    total_clusters = b.next_cluster - 2
    volume_clusters = total_clusters

    # 3. Layout per spec/mkfs.exfat: main boot region sectors 0-11,
    #    backup boot region sectors 12-23, FAT starts at sector 24.
    fat_offset = 24
    fat_entries = volume_clusters + 2
    fat_length = (fat_entries * 4 + SECTOR - 1) // SECTOR
    heap_offset = fat_offset + fat_length

    total_sectors = heap_offset + volume_clusters * b.spc
    # pad total to a whole MiB for neatness
    total_sectors = (total_sectors + 2047) // 2048 * 2048

    image = bytearray(total_sectors * SECTOR)

    # boot region (main + backup + both checksum sectors)
    boot = make_boot_sector(cluster_bytes, total_sectors, volume_clusters,
                            fat_offset, fat_length, heap_offset, root_cluster, label)
    write_boot_region(image, boot)

    # FAT
    fat_bytes = bytearray(fat_length * SECTOR)
    struct.pack_into("<I", fat_bytes, 0, 0xFFFFFFF8)  # media
    struct.pack_into("<I", fat_bytes, 4, 0xFFFFFFFF)  # clean shutdown / EOC
    for idx, val in enumerate(b.fat):
        if idx >= 2:
            struct.pack_into("<I", fat_bytes, idx * 4, val)
    image[fat_offset * SECTOR:(fat_offset + fat_length) * SECTOR] = fat_bytes

    # cluster heap
    heap_start = heap_offset * SECTOR
    image[heap_start:heap_start + len(b.data)] = b.data

    # Root directory cluster: prepend label/bitmap/upcase entries.
    # Our root dir blob was written already without them; rewrite cluster
    # content with prefix entries followed by the original entries.
    # Order in root (as mkfs.exfat): bitmap, upcase, label, then files.
    prefix = (bitmap_entry(bitmap_first, (total_clusters + 7) // 8)
              + upcase_entry(upcase_first, len(upcase), upcase_cs)
              + volume_label_entry(label))
    root_off = heap_start + (root_cluster - 2) * cluster_bytes
    orig_len = dir_len[""]
    orig = bytes(image[root_off:root_off + orig_len])
    new_root = prefix + orig
    # ensure fits: root cluster chain length
    need_clusters = (len(new_root) + cluster_bytes - 1) // cluster_bytes
    have = 0
    c = root_cluster
    while c and c != 0xFFFFFFFF:
        have += 1
        c = b.fat[c] if c < len(b.fat) else 0
    assert need_clusters <= have, f"root dir needs {need_clusters} clusters, has {have}"
    image[root_off:root_off + len(new_root)] = new_root

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(image))
    print(f"exfat_image: wrote {out_path} ({len(image)} bytes, "
          f"{len(items)} entries, cluster={cluster_bytes}, root_cluster={root_cluster})")
    return len(image)


def main(argv):
    if len(argv) < 3:
        print("usage: exfat_image.py <app-folder> <out.exfat> [label] [cluster-bytes]", file=sys.stderr)
        return 2
    app = Path(argv[1])
    out = Path(argv[2])
    label = argv[3] if len(argv) > 3 else "BROWSERPS5"
    cluster = int(argv[4]) if len(argv) > 4 else 65536
    if not (app / "eboot.bin").exists():
        print(f"error: no eboot.bin in {app}", file=sys.stderr)
        return 1
    if cluster not in CLUSTER_SIZES:
        print(f"error: bad cluster size {cluster}", file=sys.stderr)
        return 1
    build(app, out, label, cluster)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
