
rule convert_genotype:
    input:
        pgen   = get_pgen,
        sample = config["sample_file"],
    output:
        vcf = out_path("chr{chrom}.vcf.gz"),
        log = out_path("chr{chrom}_conversion_time.log"),
    params:
        iprefix = lambda wc, input: input.pgen.replace(".pgen", ""),
        oprefix = lambda wc, output: output.vcf.replace(".vcf.gz", ""),
        mac   = config["plink"]["mac"],
        mymem = config["plink"]["memory"],
    benchmark:
        ws_path("benchmarks/convert_genotype/chr{chrom}.tsv")
    resources:
        runtime = lambda wc, attempt: attempt * 600,
    shell:
        """
        source /exchange/healthds/singularity_functions

        echo "Converting PGEN to VCF: {input.pgen}"

        /usr/bin/time -v -o {output.log} \
        singularity run "$SINGULARITY_DIR/plink2_latest.sif" \
        plink2 \
          --export  vcf 'bgz' 'vcf-dosage=DS-force' 'id-paste=iid' 'id-delim=-' \
          --keep    {input.sample} \
          --mac     {params.mac} \
          --pfile   {params.iprefix} \
          --out     {params.oprefix} \
          --threads {threads} \
          --memory  {params.mymem}


        echo "Successfully converted PGEN to VCF: {output.vcf}"
        echo "Now indexing VCF..."

        if [[ $? -eq 0 ]]; then
            tabix -f -@ {threads} -p vcf  {output.vcf}
        fi

        echo "Successfully indexed VCF."
        date
        """
