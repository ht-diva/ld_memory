
rule qc_geno:
    input:
        vcf = rules.subset_geno.output.vcf,
        counts = rules.subset_geno.output.counts,
    output:
        pgen = ws_path("pgen/{locus}_qced.pgen"),
        log  = ws_path("time/{locus}_qc_time.log"),
        counts = ws_path("stats/{locus}_variant_counts.tsv"),
    params:
        prefix = lambda wc, output: output.pgen.replace(".pgen", ""),
        maf   = config["plink"]["maf"],
        mycpu = config["plink"]["cpu"],
        mymem = config["plink"]["memory"],
    benchmark:
        ws_path("benchmarks/qc_geno/{locus}.tsv")
    resources:
        runtime = lambda wc, attempt: attempt * 60,
    shell:
        """
        set -euo pipefail
        source /exchange/healthds/singularity_functions
            
        echo "Initial region: {wildcards.locus}"

        # Extract previous variant counts
        n_before=$(awk '$1=="before_subsetting" {{print $2}}' {input.counts})
        n_subset=$(awk '$1=="after_subsetting" {{print $2}}' {input.counts})

        echo "Variants before subsetting: $n_before"
        echo "Variants after subsetting: $n_subset"
        echo "Converting VCF to PGEN with MAF threshold {params.maf}..."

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

        # Count variants retained after MAF filtering
        n_maf=$(awk '!/^#/ && NF {{n++}} END {{print n+0}}' \
            {params.prefix}.pvar)

        echo "Variants after MAF filtering: $n_maf"

        # Save per-locus variant counts
        mkdir -p "$(dirname {output.counts})"

        printf "locus\\tvariants_vcf_original\\tvariants_vcf_subset\\tvariants_pgen_qced\\n" \
            > {output.counts}

        printf "{wildcards.locus}\\t%s\\t%s\\t%s\\n" \
            "$n_before" "$n_subset" "$n_maf" >> {output.counts}

        echo "Variant counts saved to: {output.counts}"
        """
