// Shared by the journal screen and the copies the device prepares (robot de tous les rôles, 01/01/2027: each domain of
// « Journal de l’établissement » asked for the network).
// Domains of the journal: each groups the entity types the server records (one filter, several types).
export const DOMAINS:{key:string;label:string;icon:string;types:string[]}[]=[
  {key:'finance',label:'Finances',icon:'finance',types:['FinancePayment','FinanceReceipt','CashExpense','CashDay','AdvanceFund','FinancialDecision','ChargeResponsibility','GeneratedReport','financial_history_import_batch','AnticipationPlan','AnticipationMembership','Tariff','FeeType','SchoolPaymentPolicy','SchoolBillingPolicy','StaffNoncashSettlement','OFFLINE_FINANCE_LEASE']},
  {key:'schooling',label:'Élèves et inscriptions',icon:'students',types:['Family','Student','student_import_batch','AdmissionCondition','material_contribution','ContributionType','BenefitPolicy']},
  {key:'staff',label:'Personnel',icon:'users',types:['Staff','StaffMember','StaffAssignment','StaffFunction','StaffAccessLink','StaffStudentLink','StaffStudentFinancePreference','staff_import_batch']},
  {key:'settings',label:'Paramétrage',icon:'settings',types:['School','SchoolBranding','SchoolClass','SchoolSection','SchoolOption','AcademicYear','SchoolPolicy','SchoolPrintSettings','SchoolProduct','inventory_item','CommunicationSettings','CommunicationTemplate','SchoolSmsWallet']},
  {key:'access',label:'Accès et sécurité',icon:'lock',types:['school_membership','SchoolMembership','Membership','rbac_role','rbac_assignment','rbac_change_request','User','UserSecurity']},
];
