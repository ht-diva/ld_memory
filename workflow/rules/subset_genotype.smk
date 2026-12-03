
rule subset_geno:
    input:
        vcf = get_geno,
    output:
        vcf = ws_path("vcf/{locus}.vcf.gz"),
        log_subset = ws_path("time/{locus}_tabix_subset_time.log"),
        log_index  = ws_path("time/{locus}_tabix_index_time.log"),
    params:
        region = lambda wc: expand_region(wc),
        mycpu = config["plink"]["cpu"]
    conda:
        "../envs/htslib.yaml"
    benchmark:
        ws_path("benchmarks/subset_geno/{locus}.tsv")
    shell:
        """
        source /exchange/healthds/singularity_functions
            
        echo "Initial region: {wildcards.locus}"

        chr={params.region[chr]}
        beg={params.region[start]}
        end={params.region[end]}

        echo "Extended region: $chr:$beg-$end"

        /usr/bin/time -v -o {output.log_subset} tabix \
        {input.vcf} \
        $chr:$beg-$end \
        -h \
        --threads {params.mycpu} \
        | bgzip > {output.vcf}

        echo "Successfully subsetted chromosomal VCF to region's variants: {output.vcf}"
        echo "Now indexing VCF..."

        if [[ $? -eq 0 ]]; then
            /usr/bin/time -v -o {output.log_index} tabix \
            -f \
            -@ {params.mycpu} \
            -p vcf {output.vcf}
        fi
        
        echo "Successfully created index file: {output.vcf}.tbi"
        
        """
