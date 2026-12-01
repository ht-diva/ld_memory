
rule compute_ld:
    input:
        pgen = rules.qc_geno.output.pgen,
    output:
        ld_matrix = ws_path("ld/{locus}_ld.matrix"),
        ld_header = ws_path("ld/{locus}_ld.header"),
        log = ws_path("time/{locus}_ld_time.log"),
    params:
        region = lambda wc: expand_region(wc),
        prefix = lambda wc, input: input.pgen.replace(".pgen", ""),
        matrix = lambda wc, output: output.ld_matrix.replace(".matrix", ""),
        annotation_flag = "--set-all-var-ids @:#:\$a:\$r" if config.get("allow_snpid_annotation", False) else "",
        mycpu = config["plink"]["cpu"],
        mymem = config["plink"]["memory"]
    shell:
        """
        source /exchange/healthds/singularity_functions
            
        echo "Initial region: {wildcards.locus}"

        chr={params.region[chr]}
        beg={params.region[start]}
        end={params.region[end]}

        echo "Extended region: $chr:$beg-$end"
        echo "Computing LD matrix for entire varinats in PGEN..."

        /usr/bin/time -v -o {output.log} \
        singularity run "$SINGULARITY_DIR/plink2_latest.sif" plink2 \
        --r-unphased 'triangle' 'ref-based' \
        {params.annotation_flag} \
        --pfile   {params.prefix} \
        --out     {params.matrix} \
        --chr     $chr \
        --from-bp $beg \
        --to-bp   $end \
        --threads {params.mycpu} \
        --memory  {params.mymem}


        echo "Done. Now renaming LD matrix and its header..."
        if [[ $? -eq 0 ]]; then
            mv "{params.matrix}.unphased.vcor1" \
                "{params.matrix}.matrix"

            mv "{params.matrix}.unphased.vcor1.vars" \
                "{params.matrix}.header"
        fi
        """
