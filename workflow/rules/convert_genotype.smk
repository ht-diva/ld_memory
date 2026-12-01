
rule convert_genotype:
    input:
        pgen   = get_pgen,
        sample = config["sample_file"],
    output:
        vcf = ws_path("vcf/chr${chr}.vcf.gz"),
        log = ws_path("vcf/chr${chr}_conversion_time.log"),
    params:
        prefix = lambda wc, output: output.pgen.replace(".vcf.gz", ""),
        chrom = "{chr}",
        mac   = config["plink"]["mac"],
        mycpu = config["plink"]["cpu"],
        mymem = config["plink"]["memory"],
    shell:
        """
        source /exchange/healthds/singularity_functions

        echo "Converting PLINK2 binary genotype to VCF: chr{params.chrom}"

        /usr/bin/time -v -o {output.log} \
        singularity run "$SINGULARITY_DIR/plink2_latest.sif" plink2 \
        --export  vcf 'bgz' 'vcf-dosage=DS-force' 'id-paste=iid' 'id-delim=-' \
        --keep    {input.sample} \
        --mac     {params.mac} \
        --pfile   {input.pgen} \
        --out     {params.prefix} \
        --threads {params.mycpu} \
        --memory  {params.mymem}


        echo "Successfully converted PGEN to VCF: {output.vcf}"
        echo "Now indexing VCF..."

        if [[ $? -eq 0 ]]; then
            tabix -f -@ {params.mycpu} -p vcf  {output.vcf}
        fi

        echo "Successfully indexed VCF: {output.vcf}.tbi"
        date
        """
