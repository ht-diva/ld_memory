
from pathlib import Path
import pandas as pd
import os
import math

# Define input for the rules
# read loci list
lb = pd.read_csv(config["region_file"])

# Create locus column
lb["locus"] = (
    lb["chr"].astype(str) + "_" +
    lb["start"].astype(str) + "_" +
    lb["end"].astype(str)
)

data = (
    lb[["locus", "chr", "start", "end"]]
    .set_index("locus", drop=False)
    .sort_index()
)

input_chrs = sorted(data["chr"].unique())

def ws_path(file_path):
    return str(Path(config.get("workspace"), file_path))

# return locus of locuseq
def get_locus(wildcards):
    return str(data.loc[wildcards, "locus"])

def get_pgen(wildcards):
    path = config.get("pgen_path")
    filename = f"{path}/chr{wildcards.chrom}.pgen"
    return str(Path(filename))

def out_path(file_path):
    return str(Path(config.get("vcf_path"), file_path))

# return genotype
def get_geno(wildcards):
    chrom = data.loc[wildcards.locus, "chr"]
    path = config.get("vcf_path")
    filename = f"{path}/chr{chrom}.vcf.gz"
    return str(Path(filename))

# Return expanded genomic coordinates
def expand_region(wildcards, buffer=None):

    if buffer is None:
        buffer = config["region_buffer"]

    region = data.loc[wildcards.locus]

    chrom = str(region["chr"])
    start = int(region["start"])
    end = int(region["end"])

    return {
        "chr": chrom,
        "start": max(1, start - int(buffer)),
        "end": end + int(buffer)
    }
