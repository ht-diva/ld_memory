
rule qc_geno:
    input:
        vcf = rules.subset_geno.output.vcf,
    output:
        pgen = ws_path("pgen/{locus}_qced.pgen"),
        log  = ws_path("time/{locus}_qc_time.log"),
    params:
        region = lambda wc: expand_region(wc),
        prefix = lambda wc, output: output.pgen.replace(".pgen", ""),
        maf   = config["plink"]["maf"],
        mycpu = config["plink"]["cpu"],
        mymem = config["plink"]["memory"],
    benchmark:
        ws_path("benchmarks/qc_geno/{locus}.tsv")
    shell:
        """
        source /exchange/healthds/singularity_functions
            
        echo "Initial region: {wildcards.locus}"

        chr={params.region[chr]}
        beg={params.region[start]}
        end={params.region[end]}

        echo "Extended region: $chr:$beg-$end"
        echo "Converting VCF to PGEN after imposing MAF filter..."

        /usr/bin/time -v -o {output.log} \
        singularity run "$SINGULARITY_DIR/plink2_latest.sif" plink2 \
        --vcf  {input.vcf} 'dosage=DS' \
        --out  {params.prefix} \
        --maf  {params.maf} \
        --make-pgen \
        --threads {params.mycpu} \
        --memory  {params.mymem}

        
        echo "Done. Now removing VCF metadata from PVAR header..."
        sed -i '/^##/d' {params.prefix}.pvar
        """
