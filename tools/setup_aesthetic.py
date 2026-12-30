"""Optional LAION linear head. Only numeric arrays are read at inference."""

from tools.setup_vision import MODEL, setup

BASE = (
    "https://raw.githubusercontent.com/LAION-AI/aesthetic-predictor/6d122adad522ab246644d9dc1c6d7a3810ee255f/"
)
NAME = "sa_0_4_vit_b_32_linear.pth"
FILES = {NAME: (3047, "c7b14cead230694acc7b9447974d3cad78003c72da032e402a303b6c2429e85f")}

if __name__ == "__main__":
    setup(MODEL, FILES, BASE)
