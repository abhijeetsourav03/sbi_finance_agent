package io.local.upi.collector;

import android.content.*;
import android.database.Cursor;
import android.database.sqlite.*;
import java.util.*;

final class Store extends SQLiteOpenHelper {
    Store(Context c){super(c,"collector.db",null,1);}
    @Override public void onCreate(SQLiteDatabase db){
        db.execSQL("CREATE TABLE observations (id TEXT PRIMARY KEY, source TEXT NOT NULL, method TEXT NOT NULL, time TEXT NOT NULL, time_kind TEXT NOT NULL, paise INTEGER NOT NULL, direction TEXT NOT NULL, status TEXT NOT NULL, party TEXT NOT NULL, vpa TEXT NOT NULL, reference TEXT NOT NULL)");
    }
    @Override public void onUpgrade(SQLiteDatabase db,int a,int b){throw new IllegalStateException("No migration");}
    private boolean insert(SQLiteDatabase db,Core.Record r){
        ContentValues v=new ContentValues();
        v.put("id",r.id);v.put("source",r.source);v.put("method",r.method);v.put("time",r.time);v.put("time_kind",r.timeKind);v.put("paise",r.paise);
        v.put("direction",r.direction);v.put("status",r.status);v.put("party",r.party);v.put("vpa",r.vpa);v.put("reference",r.reference);
        return db.insertWithOnConflict("observations",null,v,SQLiteDatabase.CONFLICT_IGNORE)!=-1;
    }
    boolean add(Core.Record r){return insert(getWritableDatabase(),r);}
    int addAll(List<Core.Record> rows){
        SQLiteDatabase db=getWritableDatabase();int n=0;db.beginTransaction();
        try{for(Core.Record r:rows)if(insert(db,r))n++;db.setTransactionSuccessful();return n;}
        finally{db.endTransaction();}
    }
    List<Core.Record> list(int limit){
        List<Core.Record> out=new ArrayList<>();
        try(Cursor c=getReadableDatabase().query("observations",null,null,null,null,null,"time DESC, id",limit>0?Integer.toString(limit):null)){
            while(c.moveToNext())out.add(new Core.Record(c.getString(0),c.getString(1),c.getString(2),c.getString(3),c.getString(4),c.getLong(5),c.getString(6),c.getString(7),c.getString(8),c.getString(9),c.getString(10)));
        }return out;
    }
    long count(){return DatabaseUtilsQuery.count(getReadableDatabase());}
    void clear(){getWritableDatabase().delete("observations",null,null);}
    private static class DatabaseUtilsQuery {
        static long count(SQLiteDatabase db){try(Cursor c=db.rawQuery("SELECT COUNT(*) FROM observations",null)){c.moveToFirst();return c.getLong(0);}}
    }
}
