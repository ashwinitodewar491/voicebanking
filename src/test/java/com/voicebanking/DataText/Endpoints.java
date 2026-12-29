package com.voicebanking.DataText;

import com.voicebanking.utils.EnvConfig;

/** Base URLs come from the environment or .env, see {@link EnvConfig}. */
public final class Endpoints {

    private Endpoints() {
    }

    private static String resolveEnv() {
        return System.getProperty("env", System.getenv("ENV") != null ? System.getenv("ENV") : "prod");
    }

    /** There is no API address for dev, so -Denv=dev uses prod here. */
    public static String getBaseUrl() {
        String env = resolveEnv();
        return EnvConfig.get("stage".equalsIgnoreCase(env) ? "VB_STAGE_API_URL" : "VB_PROD_API_URL");
    }

    /** Base URL for ground-truth API calls. Resolves to stage unless -Denv=prod is set explicitly. */
    public static String getGroundTruthApiBaseUrl() {
        String env = resolveEnv();
        return EnvConfig.get("prod".equalsIgnoreCase(env) ? "VB_PROD_API_URL" : "VB_STAGE_API_URL");
    }

    public static String getUiBaseUrl() {
        String env = resolveEnv();
        if ("stage".equalsIgnoreCase(env)) return EnvConfig.get("VB_STAGE_UI_URL");
        if ("dev".equalsIgnoreCase(env)) return EnvConfig.get("VB_DEV_UI_URL");
        return EnvConfig.get("VB_PROD_UI_URL");
    }

    public static final String ACCOUNT_LIST
            = "/api/v1/accounts/list";

    public static final String CUSTOMER_INFO
            = "/api/v1/customers/info";

    public static final String ACCOUNT_BALANCE
            = "/api/v1/accounts/balance";

    public static final String BENEFICIARIES_LIST
            = "/api/v1/beneficiaries/list";

    public static final String TRANSACTIONS_LIST
            = "/api/v1/transactions/list";

    public static final String TRANSFER_MONEY
            = "/api/v1/transactions/transfer";

    public static final String LOAN_STATEMENT
            = "/api/v1/loans/statement";

    public static final String LOAN_OVERDUE
            = "/api/v1/loans/overdue";

    public static final String LOAN_SUMMARY
            = "/api/v1/loans/summary";

}
