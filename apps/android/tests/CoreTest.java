package io.local.upi.collector;
import java.util.*;
public class CoreTest {
    static int assertions;
    static void check(boolean v,String label){assertions++;if(!v)throw new AssertionError(label);}
    static Core.Record parse(String title,String body){return Core.parseNotification("com.phonepe.app",title,body,1760000000000L,"key");}
    public static void main(String[] args){
        Core.Record a=parse("Payment successful","Paid ₹1,250.50 to Example Shop. UPI reference: 123456789012");
        check(a!=null,"debit parsed");check(a.paise==125050,"exact paise");check(a.direction.equals("debit"),"debit direction");check(a.reference.equals("123456789012"),"reference parsed");check(a.status.equals("reported_success"),"success status");
        Core.Record b=parse("Payment received","Received INR 200 from Example Person");
        check(b!=null&&b.direction.equals("credit")&&b.paise==20000,"credit");
        check(parse("Payment failed","Payment to Example Person Rs. 20 failed").status.equals("failed"),"failed");
        check(parse("Payment processing","Payment to Example Person Rs. 20 pending").status.equals("pending"),"pending");
        check(parse("OTP","Paid Rs. 100. OTP 543210")==null,"secret rejected");
        check(parse("Safety","Paid Rs. 100. Never share UPI PIN")==null,"PIN rejected");
        check(parse("Payment request","Requested money ₹100")==null,"request rejected");
        check(parse("Offer","Cashback received ₹100")==null,"cashback rejected");
        check(parse("Paid","Paid ₹100 to someone; balance ₹1000")==null,"balance rejected");
        check(parse("Paid","Paid ₹100 to someone, ₹200")==null,"ambiguous amounts rejected");
        check(parse("Paid","Paid ₹12.345 to someone")==null,"invalid precision rejected");
        check(Core.parseNotification("unselected.example","Paid","Paid ₹100 to Person",0,"key")==null,"unknown app rejected");
        check(Core.APPS.size()==6,"six sources");
        check(a.id.equals(parse("Payment successful","Paid ₹1,250.50 to Example Shop. UPI reference: 123456789012").id),"stable dedup key");
        String raw=Core.IMPORT_HEADER+"\nGoogle Pay,2026-12-01,10.50,debit,reported_success,\"Shop, A\",,001234567890\n";
        Core.Record r=Core.importCsv(raw).get(0);check(r.paise==1050&&r.party.equals("Shop, A")&&r.reference.equals("001234567890"),"historical fields preserved");
        check(r.timeKind.equals("user_supplied_date"),"date-only retained");
        String noRef=Core.IMPORT_HEADER+"\nBHIM,2026-12-01,10,debit,unknown,A,,\nBHIM,2026-12-01,10,debit,unknown,A,,\n";
        List<Core.Record> rows=Core.importCsv(noRef);
        check(rows.size()==2&&!rows.get(0).id.equals(rows.get(1).id),"same amount rows not collapsed");
        check(rows.get(0).id.equals(Core.importCsv(noRef).get(0).id),"same exact file dedup");
        try{Core.importCsv("wrong\n");throw new AssertionError("invalid header");}catch(IllegalArgumentException expected){assertions++;}
        try{Core.importCsv(raw.replace("10.50","10.501"));throw new AssertionError("fraction paise");}catch(IllegalArgumentException expected){assertions++;}
        check(Core.csvLine(new String[]{"=1+2","A,\"B\""}).equals("\"'=1+2\",\"A,\"\"B\"\"\"\r\n"),"formula safety and quoting");
        System.out.println("PASS: "+assertions+" assertions");
    }
}
