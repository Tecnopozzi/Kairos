import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

class RestApi {
    private final Map<String, User> users;

    RestApi(User... users) {
        this.users = new HashMap<>();
        for (User user : users) {
            this.users.put(user.name(), user);
        }
    }

    String get(String url) {
        return get(url, null);
    }

    String get(String url, JSONObject payload) {
        if (!"/users".equals(url)) {
            return "";
        }

        List<User> userList;
        if (payload != null && payload.has("users")) {
            JSONArray names = payload.getJSONArray("users");
            userList = new ArrayList<>();
            for (int i = 0; i < names.length(); i++) {
                String name = names.getString(i);
                User user = users.get(name);
                if (user != null) {
                    userList.add(user);
                }
            }
        } else {
            userList = new ArrayList<>(users.values());
        }

        // Sort by name
        userList.sort((u1, u2) -> u1.name().compareTo(u2.name()));

        JSONArray usersJson = new JSONArray();
        for (User user : userList) {
            usersJson.put(userToJson(user));
        }

        JSONObject response = new JSONObject();
        response.put("users", usersJson);
        return response.toString();
    }

    String post(String url, JSONObject payload) {
        if ("/add".equals(url)) {
            if (payload.has("user")) {
                String name = payload.getString("user");
                if (!users.containsKey(name)) {
                    User newUser = User.builder().setName(name).build();
                    users.put(name, newUser);
                    return userToJson(newUser).toString();
                }
            }
            return "";
        } else if ("/iou".equals(url)) {
            if (payload.has("lender") && payload.has("borrower") && payload.has("amount")) {
                String lenderName = payload.getString("lender");
                String borrowerName = payload.getString("borrower");
                double amount = payload.getDouble("amount");

                User lender = users.get(lenderName);
                User borrower = users.get(borrowerName);

                if (lender != null && borrower != null) {
                    List<Iou> newLenderOwes = new ArrayList<>(lender.owes());
                    List<Iou> newLenderOwedBy = new ArrayList<>(lender.owedBy());
                    newLenderOwedBy.add(new Iou(borrowerName, amount));

                    List<Iou> newBorrowerOwes = new ArrayList<>(borrower.owes());
                    List<Iou> newBorrowerOwedBy = new ArrayList<>(borrower.owedBy());
                    newBorrowerOwes.add(new Iou(lenderName, amount));

                    User updatedLender = rebuildUser(lender, newLenderOwes, newLenderOwedBy);
                    User updatedBorrower = rebuildUser(borrower, newBorrowerOwes, newBorrowerOwedBy);

                    users.put(lenderName, updatedLender);
                    users.put(borrowerName, updatedBorrower);

                    List<User> updatedUsers = new ArrayList<>();
                    updatedUsers.add(updatedLender);
                    updatedUsers.add(updatedBorrower);
                    updatedUsers.sort((u1, u2) -> u1.name().compareTo(u2.name()));

                    JSONArray usersJson = new JSONArray();
                    for (User u : updatedUsers) {
                        usersJson.put(userToJson(u));
                    }

                    JSONObject response = new JSONObject();
                    response.put("users", usersJson);
                    return response.toString();
                }
            }
            return "";
        }
        return "";
    }

    private User rebuildUser(User original, List<Iou> newOwes, List<Iou> newOwedBy) {
        User.Builder builder = User.builder().setName(original.name());
        for (Iou iou : newOwes) {
            builder.owes(iou.name(), iou.amount());
        }
        for (Iou iou : newOwedBy) {
            builder.owedBy(iou.name(), iou.amount());
        }
        return builder.build();
    }

    private JSONObject userToJson(User user) {
        JSONObject json = new JSONObject();
        json.put("name", user.name());

        JSONObject owesMap = new JSONObject();
        for (Iou iou : user.owes()) {
            owesMap.put(iou.name(), iou.amount());
        }
        json.put("owes", owesMap);

        JSONObject owedByMap = new JSONObject();
        for (Iou iou : user.owedBy()) {
            owedByMap.put(iou.name(), iou.amount());
        }
        json.put("owed_by", owedByMap);

        json.put("balance", user.balance());

        return json;
    }
}
