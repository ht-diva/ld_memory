
rule subset_geno:
    input:
        vcf = get_geno,
    output:
        vcf = ws_path("vcf/{locus}.vcf.gz"),
        tbi = ws_path("vcf/{locus}.vcf.gz.tbi"),
        log_subset = ws_path("time/{locus}_tabix_subset_time.log"),
        log_index  = ws_path("time/{locus}_tabix_index_time.log"),
        counts = temp(ws_path("report/{locus}_variant_counts.tsv")),
    params:
        region = lambda wc: expand_region(wc),
        mycpu = config["plink"]["cpu"]
    conda:
        "../envs/htslib.yaml"
    resources:
        runtime = lambda wc, attempt: attempt * 60,
    benchmark:
        ws_path("benchmarks/subset_geno/{locus}.tsv")
    shell:
        """
        set -euo pipefail
        source /exchange/healthds/singularity_functions
            
        echo "Initial region: {wildcards.locus}"

        chr={params.region[chr]}
        beg={params.region[start]}
        end={params.region[end]}

        echo "Extended region: $chr:$beg-$end"

        # Count variants in original chromosome-level VCF
        n_before=$(bcftools index -n {input.vcf})

        echo "Variants before subsetting: $n_before"

        /usr/bin/time -v -o {output.log_subset} \
        tabix {input.vcf} \
            $chr:$beg-$end \
            -h \
            --threads {params.mycpu} \
        | bgzip > {output.vcf}

        echo "Successfully subsetted VCF."

        /usr/bin/time -v -o {output.log_index} \
        tabix -f -@ {params.mycpu} -p vcf {output.vcf} 
        
        echo "Successfully indexed VCF."
        
        # Count variants after subsetting
        n_subset=$(bcftools index -n {output.vcf})

        echo "Variants after subsetting: $n_subset"

        # Record counts
        printf "stage\\tvariants\\n" > {output.counts}
        printf "before_subsetting\\t%s\\n" "$n_before" >> {output.counts}
        printf "after_subsetting\\t%s\\n" "$n_subset" >> {output.counts}

        echo "Variant counts saved to: {output.counts}"
        """
